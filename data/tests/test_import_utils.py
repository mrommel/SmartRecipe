from unittest.mock import patch

from bs4 import BeautifulSoup
import requests
from django.test import TestCase

from data.models import Recipe


class PageFetcherTests(TestCase):
    """Tests for the PageFetcher utility."""

    def test_is_private_ip_localhost(self):
        from data.utils import _is_private_ip
        self.assertTrue(_is_private_ip('localhost'))
        self.assertTrue(_is_private_ip('127.0.0.1'))
        self.assertTrue(_is_private_ip('10.0.0.1'))
        self.assertTrue(_is_private_ip('192.168.1.1'))
        self.assertTrue(_is_private_ip('172.16.0.1'))

    def test_is_private_ip_public(self):
        from data.utils import _is_private_ip
        self.assertFalse(_is_private_ip('www.chefkoch.de'))
        self.assertFalse(_is_private_ip('8.8.8.8'))

    def test_fetch_invalid_scheme(self):
        from data.utils import PageFetcher
        fetcher = PageFetcher('ftp://example.com/recipe')
        result = fetcher.fetch()
        self.assertIsNotNone(result.get('error'))
        self.assertIn('Unsupported scheme', result['error'])

    def test_fetch_blocked_ip(self):
        from data.utils import PageFetcher
        fetcher = PageFetcher('http://127.0.0.1/recipe')
        result = fetcher.fetch()
        self.assertIsNotNone(result.get('error'))
        self.assertIn('SSRF', result['error'])

    def test_fetch_timeout(self):
        from data.utils import PageFetcher
        import requests as req
        with patch('data.utils.requests.get') as mock_get:
            mock_get.side_effect = req.exceptions.Timeout('Connection timed out')
            fetcher = PageFetcher('http://example.com/recipe', timeout=1)
            result = fetcher.fetch()
            self.assertIsNotNone(result.get('error'))
            self.assertIn('Timeout', result['error'])

    def test_extract_json_ld(self):
        from data.utils import PageFetcher
        html = '''
        <html><body>
        <script type="application/ld+json">
        {
            "@context": "https://schema.org",
            "@type": "Recipe",
            "name": "Test Recipe from JSON-LD",
            "description": "A test recipe",
            "recipeIngredient": ["200g Mehl", "3 Eier"],
            "recipeInstructions": ["Mix ingredients", "Bake at 180C"],
            "cookTime": "PT45M",
            "recipeYield": 4,
            "nutrition": {"calories": "450 kcal"}
        }
        </script>
        </body></html>
        '''
        fetcher = PageFetcher('http://example.com/recipe')
        fetcher.html = html
        fetcher.soup = BeautifulSoup(html, 'html.parser')
        fetcher._extract_json_ld()
        self.assertEqual(fetcher.structured_data.get('name'), 'Test Recipe from JSON-LD')
        self.assertEqual(fetcher.structured_data.get('teaser'), 'A test recipe')
        self.assertEqual(fetcher.structured_data.get('time'), 45)
        self.assertEqual(fetcher.structured_data.get('portions'), 4)
        self.assertEqual(fetcher.structured_data.get('calories'), 450)
        self.assertEqual(len(fetcher.structured_data.get('ingredients', [])), 2)
        self.assertEqual(len(fetcher.structured_data.get('steps', [])), 2)

    def test_extract_og_tags(self):
        from data.utils import PageFetcher
        html = '''
        <html><head>
        <meta property="og:title" content="OG Title">
        <meta property="og:description" content="OG Description">
        <meta property="og:image" content="http://example.com/image.jpg">
        </head><body></body></html>
        '''
        fetcher = PageFetcher('http://example.com/recipe')
        fetcher.html = html
        fetcher.soup = BeautifulSoup(html, 'html.parser')
        fetcher._extract_og_tags()
        self.assertEqual(fetcher.og_tags.get('og:title'), 'OG Title')
        self.assertEqual(fetcher.og_tags.get('og:description'), 'OG Description')

    def test_extract_text_content(self):
        from data.utils import PageFetcher
        html = '''
        <html><body>
        <script>var x = 1;</script>
        <p>Hello World</p>
        </body></html>
        '''
        fetcher = PageFetcher('http://example.com/recipe')
        fetcher.html = html
        fetcher.soup = BeautifulSoup(html, 'html.parser')
        fetcher._extract_text_content()
        self.assertIn('Hello World', fetcher.text_content)
        self.assertNotIn('var x = 1', fetcher.text_content)



class LLMParserTests(TestCase):
    """Tests for the LLMParser utility."""

    def test_parse_valid_response(self):
        from data.utils import LLMParser
        parser = LLMParser('test content')
        valid_json = '{"name": "Test Recipe", "steps": ["Step 1"]}'
        result = LLMParser._parse_llm_response(valid_json)
        self.assertEqual(result['name'], 'Test Recipe')
        self.assertEqual(len(result['steps']), 1)

    def test_parse_markdown_wrapped_json(self):
        from data.utils import LLMParser
        parser = LLMParser('test content')
        markdown_json = '```json\n{"name": "Markdown Recipe"}\n```'
        result = LLMParser._parse_llm_response(markdown_json)
        self.assertEqual(result['name'], 'Markdown Recipe')

    def test_parse_invalid_json(self):
        from data.utils import LLMParser
        parser = LLMParser('test content')
        result = LLMParser._parse_llm_response('not valid json')
        self.assertEqual(result, {})

    def test_parse_empty_response(self):
        from data.utils import LLMParser
        parser = LLMParser('test content')
        result = LLMParser._parse_llm_response('')
        self.assertEqual(result, {})

    @patch('data.utils.requests.post')
    def test_parse_llm_unavailable(self, mock_post):
        from data.utils import LLMParser
        mock_post.side_effect = requests.exceptions.ConnectionError('Connection refused')
        parser = LLMParser('test content')
        result = parser.parse()
        self.assertIsNotNone(result.get('error'))
        self.assertIn('LLM unavailable', result['error'])

    def test_build_prompt_with_structured_data(self):
        from data.utils import LLMParser
        structured = {'name': 'Test', 'teaser': 'A teaser'}
        parser = LLMParser('content', structured_data=structured)
        prompt = parser._build_prompt()
        self.assertIn('Test', prompt)
        self.assertIn('A teaser', prompt)



class RecipeBuilderTests(TestCase):
    """Tests for the RecipeBuilder utility."""

    def test_build_requires_name(self):
        from data.utils import RecipeBuilder
        builder = RecipeBuilder({'steps': ['Step 1']})
        with self.assertRaises(ValueError):
            builder.build()

    def test_build_creates_recipe(self):
        from data.utils import RecipeBuilder
        llm_data = {
            'name': 'Imported Recipe',
            'teaser': 'A test recipe',
            'time': 30,
            'calories': 500,
            'portions': 4,
            'ingredients': [{'name': 'Mehl', 'amount': 200, 'amount_type': 'G'}],
            'steps': ['Mix', 'Bake'],
            'categories': ['Kuchen'],
        }
        builder = RecipeBuilder(llm_data, source_url='http://example.com/recipe')
        recipe, created = builder.build()
        self.assertTrue(created)
        self.assertEqual(recipe.name, 'Imported Recipe')
        self.assertEqual(recipe.time, 30)
        self.assertEqual(recipe.source, 'http://example.com/recipe')
        self.assertEqual(recipe.step0, 'Mix')
        self.assertEqual(recipe.step1, 'Bake')

    def test_build_creates_ingredients(self):
        from data.utils import RecipeBuilder
        llm_data = {
            'name': 'Recipe with Ingredients',
            'ingredients': [
                {'name': 'Mehl', 'amount': 200, 'amount_type': 'G'},
                {'name': 'Zucker', 'amount': 100, 'amount_type': 'G'},
            ],
        }
        builder = RecipeBuilder(llm_data)
        recipe, _ = builder.build()
        self.assertEqual(recipe.ingredients().count(), 2)

    def test_build_creates_categories(self):
        from data.utils import RecipeBuilder
        llm_data = {
            'name': 'Recipe with Categories',
            'categories': ['Kuchen', 'Nachspeise'],
        }
        builder = RecipeBuilder(llm_data)
        recipe, _ = builder.build()
        self.assertEqual(recipe.categories().count(), 2)

    def test_build_duplicate_source(self):
        from data.utils import RecipeBuilder
        llm_data = {
            'name': 'Duplicate Recipe',
            'ingredients': [],
            'categories': [],
        }
        builder1 = RecipeBuilder(llm_data, source_url='http://example.com/dup')
        recipe1, created1 = builder1.build()
        self.assertTrue(created1)

        builder2 = RecipeBuilder(llm_data, source_url='http://example.com/dup')
        recipe2, created2 = builder2.build()
        self.assertFalse(created2)
        self.assertEqual(recipe1.id, recipe2.id)

    def test_build_without_source_creates_distinct_recipes(self):
        from data.utils import RecipeBuilder
        data = {'name': 'Pasted Recipe', 'ingredients': [], 'categories': []}
        first, first_created = RecipeBuilder(data).build()
        second, second_created = RecipeBuilder(data).build()
        self.assertTrue(first_created)
        self.assertTrue(second_created)
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(second.source, '')

    def test_build_truncates_steps(self):
        from data.utils import RecipeBuilder
        llm_data = {
            'name': 'Many Steps Recipe',
            'steps': [f'Step {i}' for i in range(15)],
        }
        builder = RecipeBuilder(llm_data)
        recipe, _ = builder.build()
        self.assertEqual(recipe.step0, 'Step 0')
        self.assertEqual(recipe.step9, 'Step 9 ...')

    def test_build_validates_amount_type(self):
        from data.utils import RecipeBuilder
        llm_data = {
            'name': 'Invalid Amount Type',
            'ingredients': [{'name': 'Mehl', 'amount': 1, 'amount_type': 'INVALID'}],
        }
        builder = RecipeBuilder(llm_data)
        recipe, _ = builder.build()
        ing_rel = recipe.ingredients().first()
        self.assertEqual(ing_rel.amount_type, '')



class RecipeImportFormTests(TestCase):
    """Tests for the RecipeImportForm."""

    def test_valid_form(self):
        from data.forms import RecipeImportForm
        form = RecipeImportForm(data={'url': 'https://www.example.com/recipe'})
        self.assertTrue(form.is_valid())

    def test_invalid_url(self):
        from data.forms import RecipeImportForm
        form = RecipeImportForm(data={'url': 'not-a-url'})
        self.assertFalse(form.is_valid())

    def test_empty_url(self):
        from data.forms import RecipeImportForm
        form = RecipeImportForm(data={'url': ''})
        self.assertFalse(form.is_valid())

    def test_url_too_long(self):
        from data.forms import RecipeImportForm
        long_url = 'https://example.com/' + 'a' * 2100
        form = RecipeImportForm(data={'url': long_url})
        self.assertFalse(form.is_valid())

    def test_valid_raw_text(self):
        from data.forms import RecipeTextImportForm
        form = RecipeTextImportForm(data={'raw_text': 'Suppe\n2 Karotten\nKochen.'})
        self.assertTrue(form.is_valid())

    def test_empty_raw_text(self):
        from data.forms import RecipeTextImportForm
        for value in ('', ' \n  '):
            with self.subTest(value=value):
                form = RecipeTextImportForm(data={'raw_text': value})
                self.assertFalse(form.is_valid())

    def test_raw_text_too_long(self):
        from data.forms import RecipeTextImportForm
        form = RecipeTextImportForm(data={'raw_text': 'a' * 15001})
        self.assertFalse(form.is_valid())

