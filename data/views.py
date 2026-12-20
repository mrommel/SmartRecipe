import datetime
import logging
import os
import tempfile
import time

from django.conf import settings
from django.db.models import Count, Q
from django.shortcuts import render, redirect, get_object_or_404
from django.template.loader import render_to_string

from django.http import HttpResponse
from django.http import Http404
import json

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import DjangoModelPermissions, AllowAny

from .models import (
    Recipe, RecipeTopic, RecipeCategory, Ingredient,
    RecipeIngredientRelation, RecipeBook, IngredientType,
    RecipeCategoryRelation, RecipeTopicRelation,
    RecipeBookRecipeRelation
)
from .serializers import (
    RecipeSerializer, IngredientSerializer, IngredientTypeSerializer,
    RecipeCategorySerializer, RecipeTopicSerializer, RecipeBookSerializer,
    RecipeIngredientRelationSerializer, RecipeCategoryRelationSerializer,
    RecipeTopicRelationSerializer
)
from .filters import (
    RecipeFilter, IngredientFilter, RecipeCategoryFilter,
    RecipeTopicFilter, RecipeBookFilter
)
from .forms import RecipeImportForm
from .utils import PageFetcher, LLMParser, RecipeBuilder

logger = logging.getLogger(__name__)
BASE_DIR = getattr(settings, 'BASE_DIR', os.path.dirname(os.path.dirname(__file__)))


def index(request):
    # get all receipts
    recipe_list = Recipe.objects.all
    # get root topics
    topic_list = RecipeTopic.objects.filter(parentRecipeTopic=None)

    return render(request, 'data/index.html', {
        'recipe_list': recipe_list,
        'topic_list': topic_list,
    })


def recipes(request):
    # get all recipes
    recipe_list = Recipe.objects.all

    return render(request, 'data/recipes.html', {
        'recipe_list': recipe_list,
    })


def recipe(request, recipe_id: int, recipe_name: str):
    # get receipt (or fail)
    try:
        recipe_value = Recipe.objects.get(pk=recipe_id)
    except Recipe.DoesNotExist:
        raise Http404("Recipe does not exist")

    return render(request, 'data/recipe.html', {
        'recipe': recipe_value,
    })


def category(request, category_id: int, category_name: str):
    try:
        category_value = RecipeCategory.objects.get(pk=category_id)
    except RecipeCategory.DoesNotExist:
        raise Http404("Category does not exist")

    recipes_value = category_value.recipes()

    return render(request, 'data/category.html', {
        'recipes': recipes_value,
        'category': category_value,
    })


def categories(request):
    categories_value = RecipeCategory.objects.filter(parentRecipeCategory=None)

    return render(request, 'data/categories.html', {
        'categories': categories_value,
    })


def topic(request, topic_id):
    try:
        topic_value = RecipeTopic.objects.get(pk=topic_id)
    except RecipeTopic.DoesNotExist:
        raise Http404("Topic does not exist")

    other_topics = RecipeTopic.objects.filter(parentRecipeTopic=None).exclude(pk=topic_id)[:5]

    return render(request, 'data/topic.html', {
        'topic': topic_value,
        'recipes': topic_value.recipes(),
        'other_topics': other_topics,
    })


def ingredient_search(request):
    recipe_list = Recipe.objects.all
    ingredient_list = Ingredient.objects.all()

    ingredient_name_list = []

    for ingredient in ingredient_list:
        ingredient_name = ingredient.name
        if ingredient_name is not None:
            ingredient_name = ingredient_name.replace(u'\xdf', '&szlig;')
        ingredient_name_list.append(str(ingredient_name))

    return render(request, 'data/ingredient_search.html', {
        'recipe_list': recipe_list,
        'ingredient_list': ingredient_list,
        'ingredient_name_list': ingredient_name_list,
    })


def recipes_by_ingredients(request):
    ingredient_names = request.GET.keys()[0].split(',')
    ingredients = []
    recipes = []

    for ingredient in ingredient_names:
        ingredient_objs = Ingredient.objects.filter(name__iexact=ingredient)
        if len(ingredient_objs):
            ingredients.append(ingredient_objs[0].id)

    for recipe in Recipe.objects.all():
        ranking = 0

        for receiptIngredientRelation in RecipeIngredientRelation.objects.filter(recipe=recipe):
            for ingredient_id in ingredients:
                if receiptIngredientRelation.ingredient.id == ingredient_id:
                    ranking = ranking + 1

        if ranking > 0:
            recipe_result = {'recipe_id': recipe.id, 'recipe_url': recipe.url(),
                             'recipe_image_url': recipe.image_url(), 'recipe_name': recipe.name,
                             'recipe_teaser': recipe.teaser, 'ranking': ranking}
            recipes.append(recipe_result)

    response_data = {'ingredient_names': ingredient_names, 'ingredients': ingredients, 'recipes': recipes}

    return HttpResponse(json.dumps(response_data), content_type="application/json")


def recipe_book_context(recipe_book):
    recipe_list = list(dict.fromkeys(recipe_book.recipes()))
    category_relations = RecipeCategoryRelation.objects.filter(
        recipe__in=recipe_list,
        recipeCategory__is_country=False,
    ).select_related('recipeCategory').order_by('recipeCategory__name', 'recipeCategory__pk')
    categories_by_recipe = {}
    for relation in category_relations:
        selected = categories_by_recipe.get(relation.recipe_id)
        if selected is None or (relation.is_main and not selected.is_main):
            categories_by_recipe[relation.recipe_id] = relation

    sections = {}
    for recipe_value in recipe_list:
        relation = categories_by_recipe.get(recipe_value.pk)
        category = relation.recipeCategory if relation else None
        key = category.pk if category else None
        if key not in sections:
            sections[key] = {'category': category, 'recipes': []}
        sections[key]['recipes'].append(recipe_value)

    return {
        'recipe_book': recipe_book,
        'sections': sorted(
            sections.values(),
            key=lambda section: (section['category'] is None,
                                 section['category'].path() if section['category'] else ''),
        ),
    }


def recipes_export(request, book_id):
    recipe_book = get_object_or_404(RecipeBook, pk=book_id)
    return render(request, 'data/recipes_export.html', recipe_book_context(recipe_book))


def export(request, book_id):
    recipe_book = get_object_or_404(RecipeBook, pk=book_id)
    html_string = render_to_string('data/recipes_export.html', recipe_book_context(recipe_book))
    base_url = request.build_absolute_uri('/')

    weasyprint_error = None
    prince_error = None

    # Try WeasyPrint first
    try:
        from weasyprint import HTML
        html = HTML(string=html_string, base_url=base_url)
        # presentational_hints=True makes WeasyPrint honor HTML presentational
        # attributes such as <img width/height>. Without it, images render at
        # their intrinsic pixel size (e.g. 800px), blowing up the layout and
        # spreading each recipe across several pages. Prince honored these
        # attributes by default, so this keeps parity with the previous export.
        pdf_file = html.write_pdf(presentational_hints=True)
        response = HttpResponse(pdf_file, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{recipe_book.name}.pdf"'
        return response
    except ImportError as e:
        weasyprint_error = f"not installed ({e})"
        logger.warning("WeasyPrint not available, trying Prince fallback")
    except Exception as e:
        weasyprint_error = str(e)
        logger.warning(f"WeasyPrint failed ({e}), trying Prince fallback")

    # Prince fallback: render HTML to a temp file, then call prince CLI
    try:
        import subprocess

        # Write HTML to a temp file
        html_fd, html_path = tempfile.mkstemp(suffix='.html')
        try:
            with os.fdopen(html_fd, 'w') as f:
                f.write(html_string)

            pdf_fd, pdf_path = tempfile.mkstemp(suffix='.pdf')
            os.close(pdf_fd)  # Close the fd, we only need the path
            os.unlink(pdf_path)  # Remove the file, prince will create it

            prince_cmd = [
                'prince', '--no-author-style', '--javascript',
                '-s', f'{os.path.join(BASE_DIR, "data/static/data/style_print.css")}?time={int(time.time())}',
                html_path, '-o', pdf_path,
            ]
            result = subprocess.run(prince_cmd, capture_output=True, text=True)
            if result.returncode != 0 or not os.path.exists(pdf_path):
                raise RuntimeError(f"Prince exited with code {result.returncode}: {result.stderr}")

            with open(pdf_path, "rb") as pf:
                pdf_data = pf.read()

            response = HttpResponse(pdf_data, content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="{recipe_book.name}.pdf"'
            return response

        finally:
            # Cleanup temp files
            if os.path.exists(html_path):
                os.unlink(html_path)
            if os.path.exists(pdf_path):
                os.unlink(pdf_path)

    except Exception as e:
        prince_error = str(e)
        logger.error(f"PDF export failed for book {book_id}: WeasyPrint and Prince both unavailable", exc_info=True)

    # Both engines failed
    raise Http404(
        f"PDF export failed: no PDF engine available. "
        f"WeasyPrint: {weasyprint_error or 'not installed'}. "
        f"Prince: {prince_error or 'not installed'}. "
        f"Install WeasyPrint system deps (pango, cairo, glib) via Homebrew, or install Prince from princexml.com."
    )


# =============================================================================
# Recipe Import (SRC-134)
# =============================================================================


def recipe_import(request):
    """Import a recipe from a URL using LLM-powered extraction."""
    if request.method == 'POST':
        form = RecipeImportForm(request.POST)
        if form.is_valid():
            url = form.cleaned_data['url']
            return _process_recipe_import(request, url)
    else:
        form = RecipeImportForm()

    return render(request, 'data/recipe_import.html', {
        'form': form,
        'error': None,
        'now': datetime.datetime.now(),
    })


def _process_recipe_import(request, url):
    """Process the recipe import: fetch, parse with LLM, build recipe."""
    import logging
    import traceback

    logger = logging.getLogger('data.models')
    logger.info(f"Recipe import started for URL: {url}")

    # Step 1: Fetch the page
    fetcher = PageFetcher(url)
    fetch_result = fetcher.fetch()

    if fetch_result.get('error'):
        logger.warning(f"Page fetch failed for {url}: {fetch_result['error']}")
        return render(request, 'data/recipe_import.html', {
            'form': RecipeImportForm({'url': url}),
            'error': f'Error fetching page: {fetch_result["error"]}',
            'now': datetime.datetime.now(),
        })

    # Step 2: Parse with LLM
    text_content = fetch_result.get('text_content', '')
    structured_data = fetch_result.get('structured_data', {})
    image_url = fetch_result.get('image_url')

    llm_parser = LLMParser(
        content=text_content,
        structured_data=structured_data,
        image_url=image_url,
        source_url=url,
    )
    llm_result = llm_parser.parse()

    if llm_result.get('error'):
        logger.warning(f"LLM parsing failed for {url}: {llm_result['error']}")
        logger.warning(llm_result)
        return render(request, 'data/recipe_import.html', {
            'form': RecipeImportForm({'url': url}),
            'error': f'Error parsing recipe: {llm_result["error"]}',
            'now': datetime.datetime.now(),
        })

    llm_data = llm_result.get('data', {})
    if not llm_data:
        return render(request, 'data/recipe_import.html', {
            'form': RecipeImportForm({'url': url}),
            'error': 'The LLM did not return any recipe data. Please try a different URL or enter the recipe manually.',
            'now': datetime.datetime.now(),
        })

    # Step 3: Build recipe
    try:
        recipe_builder = RecipeBuilder(llm_data, source_url=url)
        recipe, created = recipe_builder.build()
    except ValueError as e:
        logger.warning(f"Recipe build failed for {url}: {e}")
        return render(request, 'data/recipe_import.html', {
            'form': RecipeImportForm({'url': url}),
            'error': f'Invalid recipe data: {e}',
            'now': datetime.datetime.now(),
        })
    except Exception as e:
        logger.error(f"Database error during recipe import for {url}: {e}", exc_info=True)
        return render(request, 'data/recipe_import.html', {
            'form': RecipeImportForm({'url': url}),
            'error': f'Database error: {e}',
            'now': datetime.datetime.now(),
        })

    # Store source URL in session for the result page
    request.session['import_source_url'] = url

    logger.info(f"Recipe import completed: {recipe.name} (pk={recipe.id}, created={created})")

    return redirect('data.views.recipe_import_result', recipe_id=recipe.id)


def recipe_import_result(request, recipe_id):
    """Show the result of a recipe import."""
    recipe = get_object_or_404(Recipe, pk=recipe_id)
    source_url = request.session.get('import_source_url', '')

    return render(request, 'data/recipe_import_result.html', {
        'recipe': recipe,
        'source_url': source_url,
    })


# =============================================================================
# API ViewSets (SRC-136)
# =============================================================================


class RecipeViewSet(viewsets.ModelViewSet):
    queryset = Recipe.objects.all()
    serializer_class = RecipeSerializer
    filterset_class = RecipeFilter
    search_fields = ['name', 'teaser', 'description']
    ordering_fields = ['name', 'time', 'calories', 'portions', 'created_at', 'updated_at']
    permissions_classes = [DjangoModelPermissions]

    def get_queryset(self):
        qs = super().get_queryset()
        main_category = self.request.query_params.get('main_category', None)
        if main_category == 'true':
            qs = qs.filter(recipecategoryrelation__is_main=True).distinct()
        return qs

    @action(detail=True, methods=['get'], permission_classes=[AllowAny])
    def ingredients(self, request, pk=None):
        recipe = self.get_object()
        ingredients = recipe.ingredients()
        serializer = RecipeIngredientRelationSerializer(ingredients, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['get'], permission_classes=[AllowAny])
    def categories(self, request, pk=None):
        recipe = self.get_object()
        categories = recipe.categories()
        serializer = RecipeCategoryRelationSerializer(categories, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'], permission_classes=[AllowAny])
    def by_ingredient(self, request):
        ingredient_ids = request.query_params.get('ingredient', '')
        if ingredient_ids:
            ids = [int(i) for i in ingredient_ids.split(',')]
            recipes = Recipe.objects.filter(
                recipeingredientrelation__ingredient__id__in=ids
            ).annotate(
                match_count=Count('recipeingredientrelation__ingredient__id')
            ).filter(match_count__gte=len(ids)).distinct()
            serializer = self.get_serializer(recipes, many=True)
            return Response(serializer.data)
        return Response({'error': 'ingredient parameter required'}, status=400)


class IngredientViewSet(viewsets.ModelViewSet):
    queryset = Ingredient.objects.all()
    serializer_class = IngredientSerializer
    filterset_class = IngredientFilter
    search_fields = ['name']
    ordering_fields = ['name', 'important']
    permissions_classes = [DjangoModelPermissions]

    @action(detail=True, methods=['get'], permission_classes=[AllowAny])
    def recipes(self, request, pk=None):
        ingredient = self.get_object()
        relations = ingredient.recipes()
        recipe_ids = [r.recipe.id for r in relations]
        recipes = Recipe.objects.filter(id__in=recipe_ids)
        serializer = RecipeSerializer(recipes, many=True)
        return Response(serializer.data)


class IngredientTypeViewSet(viewsets.ModelViewSet):
    queryset = IngredientType.objects.all()
    serializer_class = IngredientTypeSerializer
    search_fields = ['name']
    ordering_fields = ['name']
    permissions_classes = [DjangoModelPermissions]


class RecipeCategoryViewSet(viewsets.ModelViewSet):
    queryset = RecipeCategory.objects.all()
    serializer_class = RecipeCategorySerializer
    filterset_class = RecipeCategoryFilter
    search_fields = ['name']
    ordering_fields = ['name']
    permissions_classes = [DjangoModelPermissions]

    @action(detail=True, methods=['get'], permission_classes=[AllowAny])
    def recipes(self, request, pk=None):
        category = self.get_object()
        relations = category.recipes()
        recipes = [r.recipe for r in relations]
        serializer = RecipeSerializer(recipes, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'], permission_classes=[AllowAny])
    def tree(self, request):
        root_categories = RecipeCategory.objects.filter(parentRecipeCategory=None)
        serializer = self.get_serializer(root_categories, many=True)
        return Response(serializer.data)


class RecipeTopicViewSet(viewsets.ModelViewSet):
    queryset = RecipeTopic.objects.all()
    serializer_class = RecipeTopicSerializer
    filterset_class = RecipeTopicFilter
    search_fields = ['name']
    ordering_fields = ['name']
    permissions_classes = [DjangoModelPermissions]

    @action(detail=True, methods=['get'], permission_classes=[AllowAny])
    def recipes(self, request, pk=None):
        topic = self.get_object()
        relations = topic.recipes()
        recipes = [r.recipe for r in relations]
        serializer = RecipeSerializer(recipes, many=True)
        return Response(serializer.data)


class RecipeBookViewSet(viewsets.ModelViewSet):
    queryset = RecipeBook.objects.all()
    serializer_class = RecipeBookSerializer
    filterset_class = RecipeBookFilter
    search_fields = ['name']
    ordering_fields = ['name']
    permissions_classes = [DjangoModelPermissions]

    @action(detail=True, methods=['get'], permission_classes=[AllowAny])
    def recipes(self, request, pk=None):
        book = self.get_object()
        recipes = book.recipes()
        serializer = RecipeSerializer(recipes, many=True)
        return Response(serializer.data)
