import sys
import logging
import re
import socket
import threading
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from jsonschema import validate, ValidationError
from django.conf import settings
from tqdm import tqdm
from chunkator import chunkator

from data.models import (
    Recipe,
    RecipeIngredientRelation,
    RecipeCategoryRelation,
    Ingredient,
    IngredientType,
    RecipeCategory,
)

logger = logging.getLogger(__name__)

# Valid amount_type codes from RecipeIngredientRelation
VALID_AMOUNT_TYPES = {'K', 'G', 'L', 'M', 'T', 'E', 'S', 'B', 'P', 'C', 'F', 'N', 'W', 'D', 'X', 'R', ''}

# JSON schema for LLM response validation
RECIPE_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "teaser": {"type": "string"},
        "description": {"type": "string"},
        "image_url": {"type": ["string", "null"]},
        "time": {"type": "number"},
        "calories": {"type": "number"},
        "portions": {"type": "number"},
        "ingredients": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "amount": {"type": "number"},
                    "amount_type": {"type": "string"},
                    "recipe_part": {"type": ["string", "null"]}
                },
                "required": ["name"]
            }
        },
        "steps": {
            "type": "array",
            "items": {"type": "string"}
        },
        "categories": {
            "type": "array",
            "items": {"type": "string"}
        },
        "source": {"type": "string"}
    },
    "required": ["name"]
}

# Private IP ranges to block (SSRF protection)
PRIVATE_NETWORK_PATTERNS = [
    re.compile(r'^127\.'),
    re.compile(r'^10\.'),
    re.compile(r'^172\.(1[6-9]|2[0-9]|3[01])\.'),
    re.compile(r'^192\.168\.'),
    re.compile(r'^0\.'),
    re.compile(r'^::1$'),
    re.compile(r'^fc00:'),
    re.compile(r'^fe80:'),
    re.compile(r'^localhost'),
]

_lock = threading.Lock()


def _is_private_ip(hostname: str) -> bool:
    """Check if a hostname resolves to a private/internal IP address."""
    try:
        addr_info = socket.getaddrinfo(hostname, None, socket.AF_INET)
        for info in addr_info:
            ip = info[4][0]
            for pattern in PRIVATE_NETWORK_PATTERNS:
                if pattern.match(ip):
                    return True
    except socket.gaierror:
        pass
    return False


class PageFetcher:
    """Fetches and extracts content from recipe URLs."""

    def __init__(self, url: str, timeout: int = None, max_redirects: int = None,
                 user_agent: str = None):
        self.url = url
        self.timeout = timeout or getattr(settings, 'RECIPE_IMPORT_TIMEOUT', 15)
        self.max_redirects = max_redirects or getattr(settings, 'RECIPE_IMPORT_MAX_REDIRECTS', 5)
        self.user_agent = user_agent or getattr(settings, 'RECIPE_IMPORT_USER_AGENT',
                                                 'SmartRecipe/1.0 (+https://smartrecipe.local; import bot)')
        self.html = ''
        self.soup = None
        self.image_url = None
        self.structured_data = {}
        self.meta_tags = {}
        self.og_tags = {}
        self.text_content = ''

    def fetch(self) -> dict:
        """Fetch the URL and extract all recipe data.

        Returns a dict with keys: html, image_url, structured_data, meta_tags,
        og_tags, text_content, error.
        """
        try:
            parsed = urlparse(self.url)
            hostname = parsed.hostname or ''
            if _is_private_ip(hostname):
                return {'error': f'SSRF protection: {self.url} is blocked (private/internal IP)'}
            if parsed.scheme not in ('http', 'https'):
                return {'error': f'Unsupported scheme: {parsed.scheme}'}
        except Exception as e:
            return {'error': f'Invalid URL: {e}'}

        headers = {'User-Agent': self.user_agent}
        try:
            resp = requests.get(
                self.url, headers=headers, timeout=self.timeout,
                allow_redirects=True
            )
            resp.raise_for_status()
        except requests.exceptions.Timeout:
            return {'error': f'Timeout fetching {self.url} (>{self.timeout}s)'}
        except requests.exceptions.HTTPError as e:
            return {'error': f'HTTP error: {e}'}
        except requests.exceptions.RequestException as e:
            return {'error': f'Failed to fetch {self.url}: {e}'}

        self.html = resp.text
        self.soup = BeautifulSoup(self.html, 'html.parser')

        self._extract_json_ld()
        self._extract_og_tags()
        self._extract_meta_tags()
        self._extract_image_url()
        self._extract_text_content()

        return {
            'html': self.html,
            'image_url': self.image_url,
            'structured_data': self.structured_data,
            'meta_tags': self.meta_tags,
            'og_tags': self.og_tags,
            'text_content': self.text_content,
            'error': None,
        }

    def _extract_json_ld(self):
        """Extract JSON-LD Recipe markup from the page."""
        for script in self.soup.find_all('script', type='application/ld+json'):
            try:
                data = script.string
                if not data:
                    continue
                parsed = __import__('json').loads(data)
                recipe = self._find_recipe_in_json(parsed)
                if recipe:
                    self.structured_data.update(recipe)
                    if not self.image_url and recipe.get('image'):
                        img = recipe['image']
                        if isinstance(img, dict):
                            img = img.get('url', '')
                        elif isinstance(img, list):
                            img = img[0] if img else ''
                        self.image_url = self._resolve_url(img)
            except (ValueError, __import__('json').JSONDecodeError):
                continue

    @staticmethod
    def _find_recipe_in_json(data):
        """Recursively search JSON-LD for a Recipe object."""
        if isinstance(data, dict):
            if data.get('@type') == 'Recipe' or data.get('@type') == 'http://schema.org/Recipe':
                return PageFetcher._normalize_recipe(data)
            for key, value in data.items():
                result = PageFetcher._find_recipe_in_json(value)
                if result:
                    return result
        elif isinstance(data, list):
            for item in data:
                result = PageFetcher._find_recipe_in_json(item)
                if result:
                    return result
        return None

    @staticmethod
    def _normalize_recipe(raw):
        """Normalize schema.org Recipe fields to our internal format."""
        recipe = {}
        recipe['name'] = raw.get('name', '')
        recipe['teaser'] = raw.get('description', '')[:250] if raw.get('description') else ''

        # Handle image
        img = raw.get('image')
        if img:
            if isinstance(img, dict):
                img = img.get('url', '')
            elif isinstance(img, list):
                img = img[0] if img else ''
            recipe['image_url'] = img

        # Handle time fields (can be ISO 8601 duration or integer)
        cook_time = raw.get('cookTime') or raw.get('totalTime') or raw.get('prepTime')
        if cook_time:
            if isinstance(cook_time, (int, float)):
                recipe['time'] = int(cook_time)
            elif isinstance(cook_time, str):
                recipe['time'] = PageFetcher._parse_duration(cook_time)

        # Handle calories
        nutrition = raw.get('nutrition')
        if isinstance(nutrition, dict):
            calories = nutrition.get('calories', '')
            if calories:
                match = re.search(r'(\d+)', str(calories))
                if match:
                    recipe['calories'] = int(match.group(1))

        # Handle portions
        yield_val = raw.get('recipeYield')
        if yield_val:
            if isinstance(yield_val, (int, float)):
                recipe['portions'] = int(yield_val)
            elif isinstance(yield_val, str):
                match = re.search(r'(\d+)', yield_val)
                if match:
                    recipe['portions'] = int(match.group(1))

        # Handle ingredients
        ingredients = raw.get('recipeIngredient') or raw.get('ingredients')
        if ingredients:
            recipe['ingredients'] = [
                {'name': str(ing).strip()} for ing in ingredients if ing
            ]

        # Handle steps
        instructions = raw.get('recipeInstructions')
        if instructions:
            if isinstance(instructions, str):
                recipe['steps'] = [instructions]
            elif isinstance(instructions, list):
                recipe['steps'] = [
                    str(step).strip() for step in instructions if step
                ]

        # Handle categories
        categories = raw.get('recipeCategory')
        if categories:
            if isinstance(categories, str):
                recipe['categories'] = [categories]
            elif isinstance(categories, list):
                recipe['categories'] = [str(cat) for cat in categories if cat]

        # Handle source
        source_url = raw.get('url') or raw.get('source')
        if source_url:
            recipe['source'] = str(source_url)

        return recipe

    @staticmethod
    def _parse_duration(duration_str):
        """Parse ISO 8601 duration (PT1H30M) to minutes."""
        match = re.search(r'(\d+)H', duration_str)
        hours = int(match.group(1)) if match else 0
        match = re.search(r'(\d+)M', duration_str)
        minutes = int(match.group(1)) if match else 0
        match = re.search(r'(\d+)S', duration_str)
        seconds = int(match.group(1)) if match else 0
        return hours * 60 + minutes + round(seconds / 60)

    def _extract_og_tags(self):
        """Extract OpenGraph meta tags."""
        for tag in self.soup.find_all('meta', property=re.compile(r'^og:')):
            prop = tag.get('property', '')
            content = tag.get('content', '')
            if prop and content:
                self.og_tags[prop] = content
                if prop == 'og:title' and not self.structured_data.get('name'):
                    self.structured_data['name'] = content
                elif prop == 'og:description' and not self.structured_data.get('teaser'):
                    self.structured_data['teaser'] = content[:250]
                elif prop == 'og:image' and not self.image_url:
                    self.image_url = self._resolve_url(content)

    def _extract_meta_tags(self):
        """Extract HTML meta tags."""
        for tag in self.soup.find_all('meta'):
            name = tag.get('name') or tag.get('property') or ''
            content = tag.get('content', '')
            if name and content:
                self.meta_tags[name] = content
                if name in ('description', 'og:description') and not self.structured_data.get('teaser'):
                    self.structured_data['teaser'] = content[:250]

    def _extract_image_url(self):
        """Extract image URL from the page (fallback if not found in structured data)."""
        if self.image_url:
            return
        img = self.soup.find('img')
        if img:
            src = img.get('src') or img.get('data-src')
            if src:
                self.image_url = self._resolve_url(src)

    def _extract_text_content(self):
        """Strip HTML tags and extract readable text."""
        if self.soup:
            for tag in self.soup.find_all(['script', 'style', 'nav', 'footer', 'header']):
                tag.decompose()
            self.text_content = self.soup.get_text(separator='\n', strip=True)

    @staticmethod
    def _resolve_url(url, base_url=None):
        """Resolve a potentially relative URL to an absolute URL."""
        if not url:
            return ''
        return urljoin(base_url or '', url)


class LLMParser:
    """Sends recipe content to a local LLM for parsing."""

    def __init__(self, content: str, structured_data: dict = None,
                 image_url: str = None, source_url: str = None):
        self.content = content
        self.structured_data = structured_data or {}
        self.image_url = image_url
        self.source_url = source_url
        self.api_base = getattr(settings, 'SPLASH_API_BASE', 'http://127.0.0.1:11435/v1')
        self.api_key = getattr(settings, 'SPLASH_API_KEY', '829211')
        self.model = getattr(settings, 'SPLASH_MODEL', 'unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL')
        self.timeout = getattr(settings, 'SPLASH_TIMEOUT', 30)

    def parse(self) -> dict:
        """Send content to the LLM and return parsed recipe data.

        Returns a dict with keys: data, error, raw_response.
        """
        prompt = self._build_prompt()
        llm_data = None
        raw_response = None

        try:
            start_time = __import__('time').time()
            payload = {
                'model': self.model,
                'messages': [
                    {'role': 'system', 'content': self._system_prompt()},
                    {'role': 'user', 'content': prompt},
                ],
                'temperature': 0.1,
                'max_tokens': 8192,
            }
            headers = {
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {self.api_key}',
            }
            resp = requests.post(
                f'{self.api_base}/chat/completions',
                json=payload, headers=headers, timeout=self.timeout
            )
            resp.raise_for_status()
            elapsed = __import__('time').time() - start_time

            body = resp.json()
            raw_response = body.get('choices', [{}])[0].get('message', {}).get('content', '')
            logger.info(f"LLM call completed in {elapsed:.1f}s, prompt chars={len(prompt)}, response chars={len(raw_response or '')}")

            llm_data = self._parse_llm_response(raw_response)

        except requests.exceptions.Timeout:
            return {'error': f'LLM request timed out (>{self.timeout}s)'}
        except requests.exceptions.RequestException as e:
            return {'error': f'LLM unavailable: {e}'}
        except Exception as e:
            logger.error(f"LLM parsing error: {e}", exc_info=True)
            return {'error': f'LLM error: {e}'}

        if llm_data:
            # Validate against JSON schema
            try:
                validate(instance=llm_data, schema=RECIPE_JSON_SCHEMA)
            except ValidationError as e:
                logger.warning(f"LLM response validation warning: {e.message}")

        return {'data': llm_data, 'error': None, 'raw_response': raw_response}

    def _system_prompt(self):
        return (
            "You are a recipe extraction assistant. Given recipe content from a webpage or pasted text, "
            "extract the structured data and return it as a JSON object matching this schema:\n"
            "{\n"
            '  "name": "string (recipe name)",\n'
            '  "teaser": "string (short description, max 250 chars)",\n'
            '  "description": "string (full description, max 20000 chars)",\n'
            '  "image_url": "string (URL to recipe image, or null)",\n'
            '  "time": "number (total preparation time in minutes)",\n'
            '  "calories": "number (calories per portion)",\n'
            '  "portions": "number (number of portions)",\n'
            '  "ingredients": [\n'
            '    {\n'
            '      "name": "string (ingredient name)",\n'
            '      "amount": "number (quantity)",\n'
            '      "amount_type": "string (K/G/L/M/T/E/S/B/P/C/F/N/W/D/X/R or empty)",\n'
            '      "recipe_part": "string (e.g., \'Dressing\', \'Main\', null)"\n'
            '    }\n'
            '  ],\n'
            '  "steps": ["string (step 1)", "string (step 2)", "..."],\n'
            '  "categories": ["string (category name)"],\n'
            '  "source": "string (original source URL or website name)"\n'
            "}\n"
            "Rules:\n"
            "- amount_type must be one of: K, G, L, M, T, E, S, B, P, C, F, N, W, D, X, R, or empty string\n"
            "- T = Teelöffel (teaspoon), E = Esslöffel (tablespoon)\n"
            "- If a field cannot be determined, omit it or set to null/empty\n"
            "- Keep ingredient names in the original language (German if the page is in German)\n"
            "- Return ONLY valid JSON, no markdown formatting, no explanation text\n"
            "- Support up to 10 steps (step0-step9). If more than 10, combine or truncate.\n"
            "- Calories are per portion, not total."
        )

    def _build_prompt(self):
        """Build the user prompt from structured data and raw content."""
        parts = []

        # Add structured data if available
        if self.structured_data:
            parts.append("Structured data found on the page:")
            for key, value in self.structured_data.items():
                if value:
                    parts.append(f"  {key}: {value}")

        # Add image URL info
        if self.image_url:
            parts.append(f"  image_url: {self.image_url}")

        if self.source_url:
            parts.append(f"  source: {self.source_url}")

        # Add text content
        if self.content:
            text = self.content[:15000]  # Limit content size
            parts.append(f"\nRecipe content:\n{text}")

        return "\n".join(parts)

    @staticmethod
    def _parse_llm_response(raw_response: str) -> dict:
        """Parse the LLM's JSON response."""
        if not raw_response:
            return {}

        # Strip markdown code fences if present
        text = raw_response.strip()
        if text.startswith('```'):
            lines = text.split('\n')
            if lines[0].startswith('```'):
                lines = lines[1:]
            if lines[-1].startswith('```'):
                lines = lines[:-1]
            text = '\n'.join(lines)

        try:
            return __import__('json').loads(text)
        except __import__('json').JSONDecodeError:
            return {}


class RecipeBuilder:
    """Creates Recipe objects from LLM-parsed data."""

    VALID_AMOUNT_TYPES = VALID_AMOUNT_TYPES

    def __init__(self, llm_data: dict, source_url: str = ''):
        self.llm_data = llm_data
        self.source_url = source_url
        self._ingredient_cache = {}
        self._category_cache = {}

    def build(self) -> tuple:
        """Build a Recipe from LLM data.

        Returns (recipe, created) tuple where created is True if a new recipe was created.
        Raises ValueError if llm_data has no name.
        """
        name = self.llm_data.get('name', '').strip()
        if not name:
            raise ValueError("Recipe name is required")

        # Check for duplicate source URL
        if self.source_url:
            existing = Recipe.objects.filter(source=self.source_url).first()
            if existing:
                return (existing, False)

        # 1. Upsert ingredients
        ingredient_map = {}
        for ing_data in self.llm_data.get('ingredients', []):
            ing_name = ing_data.get('name', '').strip()
            if not ing_name:
                continue
            cache_key = ing_name.lower()
            if cache_key in self._ingredient_cache:
                ingredient = self._ingredient_cache[cache_key]
            else:
                ingredient, _ = Ingredient.objects.get_or_create(
                    name__iexact=ing_name,
                    defaults={'name': ing_name}
                )
                self._ingredient_cache[cache_key] = ingredient
            ingredient_map[ing_name.lower()] = ingredient

        # 2. Upsert categories
        category_map = {}
        for cat_name in self.llm_data.get('categories', []):
            cat_name = cat_name.strip()
            if not cat_name:
                continue
            cache_key = cat_name.lower()
            if cache_key in self._category_cache:
                category = self._category_cache[cache_key]
            else:
                category, _ = RecipeCategory.objects.get_or_create(
                    name__iexact=cat_name,
                    defaults={'name': cat_name}
                )
                self._category_cache[cache_key] = category
            category_map[cat_name.lower()] = category

        # 3. Create recipe
        recipe = Recipe.objects.create(
            name=name[:50],
            teaser=(self.llm_data.get('teaser', '') or '')[:250],
            description=(self.llm_data.get('description', '') or '')[:20000],
            time=int(self.llm_data.get('time', 0) or 0),
            calories=int(self.llm_data.get('calories', 0) or 0),
            portions=int(self.llm_data.get('portions', 0) or 0),
            source=self.source_url,
        )

        # 4. Create steps (step0-step9)
        steps = self.llm_data.get('steps', [])
        for i, step_text in enumerate(steps[:10]):
            step_text = str(step_text)[:1000]
            if i == 9 and len(steps) > 10:
                step_text = step_text + " ..."
            setattr(recipe, f'step{i}', step_text)

        # 5. Create ingredient relations
        for order, ing_data in enumerate(self.llm_data.get('ingredients', []), 1):
            ing_name = ing_data.get('name', '').strip().lower()
            ingredient = ingredient_map.get(ing_name)
            if ingredient:
                amount_type = ing_data.get('amount_type', '')
                if amount_type and amount_type not in self.VALID_AMOUNT_TYPES:
                    amount_type = ''
                RecipeIngredientRelation.objects.create(
                    recipe=recipe,
                    ingredient=ingredient,
                    order=order,
                    amount=float(ing_data.get('amount', 0) or 0),
                    amount_type=amount_type,
                    recipe_part=None,
                )

        # 6. Create category relations
        for cat_name, category in category_map.items():
            RecipeCategoryRelation.objects.create(
                recipe=recipe,
                recipeCategory=category,
                is_main=False,
            )

        recipe.save()
        return (recipe, True)
