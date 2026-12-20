import sys
import os
import json
from unittest.mock import patch, MagicMock

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'smartrecipe.settings')

import django
django.setup()

from bs4 import BeautifulSoup
import requests

from django.test import TestCase, RequestFactory
from django.contrib.auth.models import User
from django.http import Http404
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework import status

from data.models import (
    Recipe, RecipeTopic, RecipeCategory, Ingredient, IngredientType,
    RecipeBook, RecipeBookRecipeRelation, RecipeIngredientRelation,
    RecipeCategoryRelation, RecipeTopicRelation
)
from data.views import export, recipes_export


def _create_mock_weasyprint():
    """Create a mock weasyprint module with HTML class."""
    mock_html_class = MagicMock()
    mock_html_instance = MagicMock()
    mock_html_instance.write_pdf.return_value = b'%PDF-1.4 mock pdf content'
    mock_html_class.return_value = mock_html_instance

    mock_weasyprint = MagicMock()
    mock_weasyprint.HTML = mock_html_class

    return mock_weasyprint, mock_html_class, mock_html_instance


class PDFExportTests(TestCase):
    """Tests for the WeasyPrint-based PDF export functionality."""

    def setUp(self):
        """Create test data."""
        self.factory = RequestFactory()

        # Create a recipe book
        self.book = RecipeBook.objects.create(
            name="Test Recipe Book",
        )

        # Create a category
        self.category = RecipeCategory.objects.create(
            name="Test Category",
        )

        # Create a recipe
        self.recipe = Recipe.objects.create(
            name="Test Recipe",
            teaser="Test teaser",
            description="Test description",
            time=30,
            calories=500,
            portions=4,
            step0="Step 1",
            step1="Step 2",
        )

        # Create an ingredient type
        self.ingredient_type = IngredientType.objects.create(
            name="Test Type",
        )

        # Create an ingredient
        self.ingredient = Ingredient.objects.create(
            name="Test Ingredient",
            type=self.ingredient_type,
        )

        # Link recipe to book
        RecipeBookRecipeRelation.objects.create(
            recipeBook=self.book,
            recipe=self.recipe,
        )

        # Link recipe to category as main
        from data.models import RecipeCategoryRelation
        RecipeCategoryRelation.objects.create(
            recipe=self.recipe,
            recipeCategory=self.category,
            is_main=True,
        )

        # Link ingredient to recipe
        from data.models import RecipeIngredientRelation
        RecipeIngredientRelation.objects.create(
            recipe=self.recipe,
            ingredient=self.ingredient,
            amount=1,
            amount_type="G",
        )

    def test_export_returns_pdf(self):
        """Test that export returns a valid PDF response."""
        mock_weasyprint, mock_html_class, mock_html_instance = _create_mock_weasyprint()

        with patch.dict(sys.modules, {'weasyprint': mock_weasyprint}):
            request = self.factory.get(f'/data/export/{self.book.id}/recipes/')
            response = export(request, self.book.id)

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'application/pdf')
            self.assertIn('attachment', response['Content-Disposition'])
            self.assertIn('Test Recipe Book.pdf', response['Content-Disposition'])
            self.assertTrue(response.content.startswith(b'%PDF'))

    def test_export_nonexistent_book(self):
        """Test that export returns 404 for nonexistent book."""
        request = self.factory.get('/data/export/99999/recipes/')
        with self.assertRaises(Http404):
            export(request, 99999)

    def test_export_no_subprocess_calls(self):
        """Test that export does not use os.system or subprocess."""
        mock_weasyprint, mock_html_class, mock_html_instance = _create_mock_weasyprint()

        with patch.dict(sys.modules, {'weasyprint': mock_weasyprint}):
            request = self.factory.get(f'/data/export/{self.book.id}/recipes/')
            with patch('os.system') as mock_os_system:
                response = export(request, self.book.id)
                mock_os_system.assert_not_called()

    def test_export_uses_base_url(self):
        """Test that export uses request.build_absolute_uri for base_url."""
        mock_weasyprint, mock_html_class, mock_html_instance = _create_mock_weasyprint()

        with patch.dict(sys.modules, {'weasyprint': mock_weasyprint}):
            request = self.factory.get(f'/data/export/{self.book.id}/recipes/')
            response = export(request, self.book.id)

            # Verify HTML was called with base_url from request
            call_kwargs = mock_html_class.call_args.kwargs
            self.assertIn('base_url', call_kwargs)
            self.assertIn('http://testserver', call_kwargs['base_url'])

    def test_export_with_german_characters(self):
        """Test that export handles German characters correctly."""
        # Update recipe with German characters
        self.recipe.name = "Bratwurst mit Kartoffelsalat"
        self.recipe.description = "Traditionelles deutsches Gericht"
        self.recipe.save()

        self.ingredient.name = "Brötchen (Uberschuss)"
        self.ingredient.save()

        mock_weasyprint, mock_html_class, mock_html_instance = _create_mock_weasyprint()

        with patch.dict(sys.modules, {'weasyprint': mock_weasyprint}):
            request = self.factory.get(f'/data/export/{self.book.id}/recipes/')
            response = export(request, self.book.id)

            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.content.startswith(b'%PDF'))

    def test_export_empty_book(self):
        """Test that export works with an empty recipe book."""
        empty_book = RecipeBook.objects.create(
            name="Empty Book",
        )

        mock_weasyprint, mock_html_class, mock_html_instance = _create_mock_weasyprint()

        with patch.dict(sys.modules, {'weasyprint': mock_weasyprint}):
            request = self.factory.get(f'/data/export/{empty_book.id}/recipes/')
            response = export(request, empty_book.id)

            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.content.startswith(b'%PDF'))

    def test_recipes_export_view(self):
        """Test that recipes_export returns the HTML template."""
        request = self.factory.get(f'/data/recipes_export/{self.book.id}')
        response = recipes_export(request, self.book.id)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Test Recipe Book')
        self.assertContains(response, 'Test Recipe')

    def test_recipes_export_nonexistent_book(self):
        """Test that recipes_export returns 404 for nonexistent book."""
        request = self.factory.get('/data/recipes_export/99999')
        with self.assertRaises(Http404):
            recipes_export(request, 99999)

    def test_book_preview_toc_matches_only_rendered_book_recipes(self):
        other = Recipe.objects.create(name="Not in this book")
        RecipeCategoryRelation.objects.create(
            recipe=other, recipeCategory=self.category, is_main=True,
        )
        child = RecipeCategory.objects.create(name="Desserts", parentRecipeCategory=self.category)
        RecipeCategoryRelation.objects.filter(recipe=self.recipe).update(recipeCategory=child)
        uncategorized = Recipe.objects.create(name="Without a category")
        RecipeBookRecipeRelation.objects.create(recipeBook=self.book, recipe=uncategorized)

        response = self.client.get(f'/data/recipes_export/{self.book.id}')
        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.content, 'html.parser')
        links = [link['href'][1:] for link in soup.select('.toc-list a')]
        for target in links:
            self.assertIsNotNone(soup.find(id=target))
        self.assertEqual(len(links), len(set(links)))
        self.assertEqual(len(soup.select('article.recipe')), 2)
        self.assertEqual(len(soup.select('.toc-list .sub-chapter')), 2)
        self.assertNotIn('Not in this book', response.content.decode())
        self.assertIn('Desserts', response.content.decode())
        self.assertIn('Weitere Rezepte', response.content.decode())
        self.assertNotIn('/media/media/default.png', response.content.decode())
        self.assertIn('Test Ingredient', response.content.decode())

    def test_book_recipes_are_alphabetical_within_each_category(self):
        dessert = RecipeCategory.objects.create(name="Desserts")
        for name, category in [
            ("Zwiebelkuchen", self.category),
            ("zebra cake", dessert),
            ("Apfelkuchen", self.category),
            ("apple pie", dessert),
            ("Birnenkuchen", self.category),
        ]:
            recipe = Recipe.objects.create(name=name)
            RecipeBookRecipeRelation.objects.create(recipeBook=self.book, recipe=recipe)
            RecipeCategoryRelation.objects.create(
                recipe=recipe, recipeCategory=category, is_main=True,
            )

        expected = [
            ("Desserts", ["apple pie", "zebra cake"]),
            ("Test Category", ["Apfelkuchen", "Birnenkuchen", "Test Recipe", "Zwiebelkuchen"]),
        ]

        def assert_order(html):
            soup = BeautifulSoup(html, 'html.parser')
            self.assertEqual(
                [entry.get_text(strip=True) for entry in soup.select('.toc-list li')],
                [entry for name, recipes in expected for entry in [name, *recipes]],
            )
            self.assertEqual(
                [(section.select_one('.chapter1-category').get_text(strip=True),
                  [title.get_text(strip=True) for title in section.select('.recipe_title')])
                 for section in soup.select('section.chapter')],
                expected,
            )

        response = self.client.get(f'/data/recipes_export/{self.book.id}')
        self.assertEqual(response.status_code, 200)
        assert_order(response.content)

        mock_weasyprint, mock_html_class, _ = _create_mock_weasyprint()
        with patch.dict(sys.modules, {'weasyprint': mock_weasyprint}):
            response = export(self.factory.get(f'/data/export/{self.book.id}/recipes/'), self.book.id)
        self.assertEqual(response.status_code, 200)
        assert_order(mock_html_class.call_args.kwargs['string'])

    def test_empty_book_preview_has_no_toc_entries(self):
        empty_book = RecipeBook.objects.create(name="Empty Book")
        response = self.client.get(f'/data/recipes_export/{empty_book.pk}')
        soup = BeautifulSoup(response.content, 'html.parser')
        self.assertFalse(soup.select('.toc-list a, article.recipe'))
        self.assertIsNone(soup.select_one('nav.toc'))
        self.assertContains(response, 'Keine Rezepte vorhanden')


class RecipePageLayoutTests(TestCase):
    def setUp(self):
        self.recipe = Recipe.objects.create(
            name="Pasta", portions=2, time=25,
            description="A simple dish.", step0="Boil water.",
        )
        self.ingredient = Ingredient.objects.create(name="Tomato", plural="Tomatoes")
        self.relation = RecipeIngredientRelation.objects.create(
            recipe=self.recipe, ingredient=self.ingredient,
            amount=2, amount_type='S',
        )

    def test_recipe_detail_shows_ingredients_and_prints_current_recipe(self):
        response = self.client.get(self.recipe.url())
        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.content, 'html.parser')
        self.assertEqual(soup.title.get_text(strip=True), 'Pasta - SmartRecipe')
        self.assertIn('2 Tomatoes', soup.select_one('.recipe-ingredients-list').get_text(' ', strip=True))
        self.assertIn('Boil water.', soup.select_one('#content-rezeptansichtbeschreibung').get_text())
        self.assertIn('A simple dish.', soup.select_one('#content-rezeptansichtbeschreibung').get_text())
        self.assertIsNone(soup.select_one('.pictureframe'))
        self.assertIsNone(soup.select_one('.recipe-nutrition'))
        self.assertIsNotNone(soup.select_one('button[onclick="window.print()"]'))

    def test_recipe_ingredients_follow_their_order(self):
        RecipeIngredientRelation.objects.create(
            recipe=self.recipe, ingredient=Ingredient.objects.create(name="Salt"),
            amount=1, amount_type='P', order=2,
        )
        self.relation.order = 1
        self.relation.save()
        response = self.client.get(self.recipe.url())
        soup = BeautifulSoup(response.content, 'html.parser')
        names = [entry.get_text(' ', strip=True) for entry in soup.select('.recipe-ingredients-list .ingredient')]
        self.assertIn('Tomatoes', names[0])
        self.assertIn('Salt', names[1])


class PublicPageStyleTests(TestCase):
    def setUp(self):
        self.recipe = Recipe.objects.create(name="Blueberry Cake", portions=4, time=30)
        self.category = RecipeCategory.objects.create(name="Desserts")
        self.topic = RecipeTopic.objects.create(name="Baking")
        RecipeCategoryRelation.objects.create(recipe=self.recipe, recipeCategory=self.category)
        RecipeTopicRelation.objects.create(recipe=self.recipe, recipeTopic=self.topic)

    def test_listing_pages_share_style_and_working_recipe_links(self):
        for path in ('/data/', '/data/recipes/', '/data/categories/',
                     self.category.url(), self.topic.url()):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                soup = BeautifulSoup(response.content, 'html.parser')
                self.assertIn('/static/data/css/site.css', [link.get('href') for link in soup.select('link[rel="stylesheet"]')])
                self.assertIsNotNone(soup.select_one('main#main-content'))
                self.assertIsNotNone(soup.select_one('meta[name="viewport"]'))
                self.assertNotIn('/media/None', response.content.decode())

        for path in ('/data/', '/data/recipes/', self.category.url(), self.topic.url()):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertContains(response, self.recipe.url())
                self.assertContains(response, 'Blueberry Cake')

        self.assertEqual(self.topic.url(), f'/data/topic/{self.topic.pk}')

    def test_import_page_uses_shared_style(self):
        response = self.client.get('/data/recipe/import/')
        self.assertContains(response, '/static/data/css/site.css')
        self.assertContains(response, 'Recipe URL')


# =============================================================================
# API Tests (SRC-136)
# =============================================================================


class APIRecipeBookTests(TestCase):
    """Tests for RecipeBook API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.factory = APIRequestFactory()
        self.book1 = RecipeBook.objects.create(name="Test Book 1")
        self.book2 = RecipeBook.objects.create(name="Test Book 2")
        self.user = User.objects.create_superuser('testadmin', 'test@example.com', 'password123')

    def test_list_books(self):
        response = self.client.get('/data/api/v1/books/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 2)
        self.assertEqual(len(response.json()['results']), 2)

    def test_list_books_pagination(self):
        for i in range(15):
            RecipeBook.objects.create(name=f"Book {i}")
        response = self.client.get('/data/api/v1/books/')
        data = response.json()
        self.assertEqual(len(data['results']), 17)

    def test_get_book_detail(self):
        response = self.client.get(f'/data/api/v1/books/{self.book1.id}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['name'], 'Test Book 1')
        self.assertEqual(response.json()['number_of_recipes'], 0)

    def test_create_book_requires_auth(self):
        response = self.client.post('/data/api/v1/books/', {'name': 'Unauthorized Book'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_book_authenticated(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post('/data/api/v1/books/', {'name': 'New Book'})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(RecipeBook.objects.filter(name='New Book').count(), 1)

    def test_update_book_authenticated(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.put(f'/data/api/v1/books/{self.book1.id}/', {'name': 'Updated Book'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.book1.refresh_from_db()
        self.assertEqual(self.book1.name, 'Updated Book')

    def test_delete_book_authenticated(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.delete(f'/data/api/v1/books/{self.book1.id}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(RecipeBook.objects.count(), 1)

    def test_search_books(self):
        response = self.client.get('/data/api/v1/books/?search=Test%20Book%201')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)

    def test_book_recipes_subcollection(self):
        recipe = Recipe.objects.create(name="Test Recipe", time=30, portions=4)
        RecipeBookRecipeRelation.objects.create(recipeBook=self.book1, recipe=recipe)
        response = self.client.get(f'/data/api/v1/books/{self.book1.id}/recipes/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)


class APIRecipeTests(TestCase):
    """Tests for Recipe API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.factory = APIRequestFactory()
        self.user = User.objects.create_superuser('testadmin', 'test@example.com', 'password123')

        # Create test data
        self.category = RecipeCategory.objects.create(name="Kuchen")
        self.topic = RecipeTopic.objects.create(name="Nachspeise")
        self.ingredient_type = IngredientType.objects.create(name="Gemuse")
        self.ingredient = Ingredient.objects.create(name="Mehl", type=self.ingredient_type)
        self.book = RecipeBook.objects.create(name="Meine Rezepte")

        self.recipe = Recipe.objects.create(
            name="Spatzenkuchen",
            teaser="Ein klassischer Ruhrkuchen",
            description="Der beliebte Kuchen",
            time=45,
            calories=450,
            portions=4,
            step0="Ofen vorheizen",
            step1="Butter und Zucker rühren"
        )

        RecipeIngredientRelation.objects.create(
            recipe=self.recipe, ingredient=self.ingredient,
            amount=200, amount_type="G"
        )
        RecipeCategoryRelation.objects.create(
            recipe=self.recipe, recipeCategory=self.category, is_main=True
        )
        RecipeTopicRelation.objects.create(
            recipe=self.recipe, recipeTopic=self.topic
        )
        RecipeBookRecipeRelation.objects.create(
            recipeBook=self.book, recipe=self.recipe
        )

    def test_list_recipes(self):
        response = self.client.get('/data/api/v1/recipes/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)

    def test_get_recipe_detail(self):
        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.id}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data['name'], 'Spatzenkuchen')
        self.assertEqual(data['time'], 45)
        self.assertEqual(data['calories'], 450)
        self.assertEqual(data['portions'], 4)
        self.assertIn('steps', data)
        self.assertIn('ingredients', data)
        self.assertIn('categories', data)
        self.assertIn('topics', data)
        self.assertIn('books', data)

    def test_recipe_steps_serialization(self):
        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.id}/')
        data = response.json()
        steps = data['steps']
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[0]['index'], 1)
        self.assertEqual(steps[0]['text'], 'Ofen vorheizen')

    def test_recipe_ingredients_serialization(self):
        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.id}/')
        data = response.json()
        ingredients = data['ingredients']
        self.assertEqual(len(ingredients), 1)
        self.assertEqual(ingredients[0]['ingredient_name'], 'Mehl')
        self.assertEqual(ingredients[0]['amount'], 200)
        self.assertEqual(ingredients[0]['amount_type'], 'G')

    def test_recipe_categories_serialization(self):
        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.id}/')
        data = response.json()
        categories = data['categories']
        self.assertEqual(len(categories), 1)
        self.assertEqual(categories[0]['category_name'], 'Kuchen')
        self.assertTrue(categories[0]['is_main'])

    def test_recipe_topics_serialization(self):
        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.id}/')
        data = response.json()
        topics = data['topics']
        self.assertEqual(len(topics), 1)
        self.assertEqual(topics[0]['topic_name'], 'Nachspeise')

    def test_recipe_books_serialization(self):
        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.id}/')
        data = response.json()
        books = data['books']
        self.assertEqual(len(books), 1)
        self.assertEqual(books[0]['name'], 'Meine Rezepte')

    def test_create_recipe_requires_auth(self):
        response = self.client.post('/data/api/v1/recipes/', {
            'name': 'Unauthorized Recipe', 'time': 30, 'portions': 4
        })
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_recipe_authenticated(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post('/data/api/v1/recipes/', {
            'name': 'New Recipe', 'time': 20, 'portions': 2, 'teaser': 'A teaser'
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Recipe.objects.filter(name='New Recipe').count(), 1)

    def test_update_recipe_authenticated(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(f'/data/api/v1/recipes/{self.recipe.id}/', {'time': 60})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.recipe.refresh_from_db()
        self.assertEqual(self.recipe.time, 60)

    def test_delete_recipe_authenticated(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.delete(f'/data/api/v1/recipes/{self.recipe.id}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(Recipe.objects.count(), 0)

    def test_search_recipes(self):
        response = self.client.get('/data/api/v1/recipes/?search=Spatzen')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)

    def test_filter_by_time(self):
        response = self.client.get('/data/api/v1/recipes/?time_lte=30')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 0)

        response = self.client.get('/data/api/v1/recipes/?time_lte=60')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)

    def test_filter_by_calories(self):
        response = self.client.get('/data/api/v1/recipes/?calories_lte=400')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 0)

    def test_ordering_recipes(self):
        recipe2 = Recipe.objects.create(name="Apple Cake", time=30, portions=4)
        response = self.client.get('/data/api/v1/recipes/?ordering=name')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        names = [r['name'] for r in response.json()['results']]
        self.assertEqual(names[0], 'Apple Cake')

    def test_recipe_ingredients_action(self):
        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.id}/ingredients/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)

    def test_recipe_categories_action(self):
        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.id}/categories/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)

    def test_recipe_by_ingredient(self):
        response = self.client.get(f'/data/api/v1/recipes/by_ingredient/?ingredient={self.ingredient.id}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)

    def test_recipe_by_ingredient_no_match(self):
        response = self.client.get('/data/api/v1/recipes/by_ingredient/?ingredient=999')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.json()), 0)

    def test_recipe_by_ingredient_missing_param(self):
        response = self.client.get('/data/api/v1/recipes/by_ingredient/')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_recipe_not_found(self):
        response = self.client.get('/data/api/v1/recipes/99999/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_recipe_timestamps(self):
        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.id}/')
        data = response.json()
        self.assertIn('created_at', data)
        self.assertIn('updated_at', data)

    def test_main_category_filter(self):
        response = self.client.get('/data/api/v1/recipes/?main_category=true')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)


class APIIngredientTests(TestCase):
    """Tests for Ingredient API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_superuser('testadmin', 'test@example.com', 'password123')
        self.ingredient_type = IngredientType.objects.create(name="Gemuse")
        self.ingredient = Ingredient.objects.create(
            name="Mehl", plural="Mehle", type=self.ingredient_type, important=True
        )

    def test_list_ingredients(self):
        response = self.client.get('/data/api/v1/ingredients/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)

    def test_get_ingredient_detail(self):
        response = self.client.get(f'/data/api/v1/ingredients/{self.ingredient.id}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data['name'], 'Mehl')
        self.assertEqual(data['type_name'], 'Gemuse')
        self.assertTrue(data['important'])

    def test_search_ingredients(self):
        response = self.client.get('/data/api/v1/ingredients/?search=mehl')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)

    def test_filter_by_type(self):
        response = self.client.get(f'/data/api/v1/ingredients/?type={self.ingredient_type.id}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)

    def test_filter_by_important(self):
        response = self.client.get('/data/api/v1/ingredients/?important=true')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)

    def test_ingredient_recipes_subcollection(self):
        recipe = Recipe.objects.create(name="Test Recipe", time=30, portions=4)
        RecipeIngredientRelation.objects.create(
            recipe=recipe, ingredient=self.ingredient, amount=100, amount_type="G"
        )
        response = self.client.get(f'/data/api/v1/ingredients/{self.ingredient.id}/recipes/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)

    def test_create_ingredient_requires_auth(self):
        response = self.client.post('/data/api/v1/ingredients/', {'name': 'Butter'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_ingredient_authenticated(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post('/data/api/v1/ingredients/', {
            'name': 'Butter', 'type': self.ingredient_type.id
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)


class APIIngredientTypeTests(TestCase):
    """Tests for IngredientType API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_superuser('testadmin', 'test@example.com', 'password123')
        self.ingredient_type = IngredientType.objects.create(name="Gemuse")

    def test_list_types(self):
        response = self.client.get('/data/api/v1/ingredient-types/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)

    def test_get_type_detail(self):
        response = self.client.get(f'/data/api/v1/ingredient-types/{self.ingredient_type.id}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['name'], 'Gemuse')

    def test_search_types(self):
        response = self.client.get('/data/api/v1/ingredient-types/?search=gemuse')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)


class RecipeCategoryAdminTests(TestCase):
    def test_changelist_shows_recipe_counts_including_child_categories(self):
        admin_user = User.objects.create_superuser('categoryadmin', 'category@example.com', 'password123')
        self.client.force_login(admin_user)
        parent = RecipeCategory.objects.create(name='Parent')
        child = RecipeCategory.objects.create(name='Child', parentRecipeCategory=parent)
        RecipeCategory.objects.create(name='Empty')
        recipe = Recipe.objects.create(name='Child recipe')
        RecipeCategoryRelation.objects.create(recipe=recipe, recipeCategory=child)

        response = self.client.get('/admin/data/recipecategory/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['cl'].list_display,
            ['action_checkbox', 'name', 'thumbnail', 'path', 'number_of_recipes'],
        )
        self.assertEqual(
            {category.name: category.number_of_recipes() for category in response.context['cl'].result_list},
            {'Parent': 1, 'Child': 1, 'Empty': 0},
        )
        self.assertContains(response, '<td class="field-number_of_recipes">1</td>', count=2, html=True)
        self.assertContains(response, '<td class="field-number_of_recipes">0</td>', html=True)


class APIRecipeCategoryTests(TestCase):
    """Tests for RecipeCategory API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_superuser('testadmin', 'test@example.com', 'password123')
        self.root_category = RecipeCategory.objects.create(name="Geback")
        self.child_category = RecipeCategory.objects.create(
            name="Kuchen", parentRecipeCategory=self.root_category
        )
        self.country_category = RecipeCategory.objects.create(
            name="Italien", is_country=True
        )

    def test_list_root_categories(self):
        response = self.client.get('/data/api/v1/categories/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 3)

    def test_get_category_detail(self):
        response = self.client.get(f'/data/api/v1/categories/{self.root_category.id}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data['name'], 'Geback')
        self.assertEqual(data['path'], 'Geback')
        self.assertEqual(data['parent_id'], None)
        self.assertIn('children', data)

    def test_category_tree(self):
        response = self.client.get('/data/api/v1/categories/tree/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        categories = response.json()
        self.assertEqual(len(categories), 2)

    def test_filter_by_parent(self):
        response = self.client.get(f'/data/api/v1/categories/?parent={self.root_category.id}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)
        self.assertEqual(response.json()['results'][0]['name'], 'Kuchen')

    def test_filter_by_is_country(self):
        response = self.client.get('/data/api/v1/categories/?is_country=true')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)
        self.assertEqual(response.json()['results'][0]['name'], 'Italien')

    def test_category_recipes_subcollection(self):
        recipe = Recipe.objects.create(name="Test Recipe", time=30, portions=4)
        RecipeCategoryRelation.objects.create(
            recipe=recipe, recipeCategory=self.root_category
        )
        response = self.client.get(f'/data/api/v1/categories/{self.root_category.id}/recipes/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)

    def test_create_category_requires_auth(self):
        response = self.client.post('/data/api/v1/categories/', {'name': 'Neue Kategorie'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_category_authenticated(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post('/data/api/v1/categories/', {'name': 'Neue Kategorie'})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)


class APIRecipeTopicTests(TestCase):
    """Tests for RecipeTopic API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_superuser('testadmin', 'test@example.com', 'password123')
        self.root_topic = RecipeTopic.objects.create(name="Nachspeise")
        self.child_topic = RecipeTopic.objects.create(
            name="Kuchen", parentRecipeTopic=self.root_topic
        )

    def test_list_topics(self):
        response = self.client.get('/data/api/v1/topics/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 2)

    def test_get_topic_detail(self):
        response = self.client.get(f'/data/api/v1/topics/{self.root_topic.id}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data['name'], 'Nachspeise')
        self.assertEqual(data['path'], 'Nachspeise')
        self.assertIn('children', data)

    def test_topic_recipes_subcollection(self):
        recipe = Recipe.objects.create(name="Test Recipe", time=30, portions=4)
        RecipeTopicRelation.objects.create(recipe=recipe, recipeTopic=self.root_topic)
        response = self.client.get(f'/data/api/v1/topics/{self.root_topic.id}/recipes/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)

    def test_filter_by_parent(self):
        response = self.client.get(f'/data/api/v1/topics/?parent={self.root_topic.id}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 1)

    def test_create_topic_requires_auth(self):
        response = self.client.post('/data/api/v1/topics/', {'name': 'Neues Thema'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_topic_authenticated(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post('/data/api/v1/topics/', {'name': 'Neues Thema'})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)


class APIAuthenticationTests(TestCase):
    """Tests for API authentication and permissions."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_superuser('testadmin', 'test@example.com', 'password123')
        self.recipe = Recipe.objects.create(name="Test Recipe", time=30, portions=4)

    def test_anonymous_can_read(self):
        response = self.client.get('/data/api/v1/recipes/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_anonymous_cannot_write(self):
        response = self.client.post('/data/api/v1/recipes/', {'name': 'New'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        response = self.client.put(f'/data/api/v1/recipes/{self.recipe.id}/', {'name': 'Updated'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        response = self.client.delete(f'/data/api/v1/recipes/{self.recipe.id}/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_authenticated_can_write(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post('/data/api/v1/recipes/', {
            'name': 'New Recipe', 'time': 30, 'portions': 4
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_pagination_format(self):
        for i in range(25):
            Recipe.objects.create(name=f"Recipe {i}", time=30, portions=4)
        response = self.client.get('/data/api/v1/recipes/')
        data = response.json()
        self.assertIn('count', data)
        self.assertIn('next', data)
        self.assertIn('previous', data)
        self.assertIn('results', data)
        self.assertEqual(len(data['results']), 20)


class APIErrorHandlingTests(TestCase):
    """Tests for API error handling."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_superuser('testadmin', 'test@example.com', 'password123')

    def test_not_found_returns_404(self):
        response = self.client.get('/data/api/v1/recipes/99999/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        data = response.json()
        self.assertIn('status_code', data)

    def test_method_not_allowed(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.delete('/data/api/v1/recipes/')
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_error_includes_status_code(self):
        response = self.client.get('/data/api/v1/recipes/99999/')
        data = response.json()
        self.assertEqual(data['status_code'], 404)


# =============================================================================
# Recipe Import Tests (SRC-134)
# =============================================================================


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


class RecipeImportViewTests(TestCase):
    """Tests for the recipe import views."""

    def setUp(self):
        self.factory = RequestFactory()

    def test_import_get_returns_form(self):
        from data.views import recipe_import
        request = self.factory.get('/data/recipe/import/')
        response = recipe_import(request)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Recipe URL')
        self.assertContains(response, 'Rezepttext')
        self.assertContains(response, 'name="raw_text"')

    def test_import_post_invalid_form(self):
        from data.views import recipe_import
        request = self.factory.post('/data/recipe/import/', {'url': 'not-a-url'})
        request.session = {}
        response = recipe_import(request)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'not-a-url')

    @patch('data.views.PageFetcher')
    def test_import_fetch_error(self, mock_fetcher_class):
        from data.views import recipe_import
        mock_fetcher = MagicMock()
        mock_fetcher.fetch.return_value = {'error': 'Connection refused', 'text_content': '', 'structured_data': {}, 'image_url': None}
        mock_fetcher_class.return_value = mock_fetcher
        request = self.factory.post('/data/recipe/import/', {'url': 'http://example.com/recipe'})
        response = recipe_import(request)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Error fetching page')

    @patch('data.views.LLMParser')
    @patch('data.views.PageFetcher')
    def test_import_llm_unavailable(self, mock_fetcher_class, mock_llm_class):
        from data.views import recipe_import
        mock_fetcher = MagicMock()
        mock_fetcher.fetch.return_value = {
            'error': None, 'text_content': 'content', 'structured_data': {}, 'image_url': None
        }
        mock_fetcher_class.return_value = mock_fetcher
        mock_llm = MagicMock()
        mock_llm.parse.return_value = {'error': 'LLM unavailable', 'data': {}, 'raw_response': None}
        mock_llm_class.return_value = mock_llm
        request = self.factory.post('/data/recipe/import/', {'url': 'http://example.com/recipe'})
        response = recipe_import(request)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Error parsing recipe')

    @patch('data.views.RecipeBuilder')
    @patch('data.views.LLMParser')
    @patch('data.views.PageFetcher')
    def test_import_success(self, mock_fetcher_class, mock_llm_class, mock_builder_class):
        from data.views import recipe_import
        from data.models import Recipe
        initial_count = Recipe.objects.count()
        mock_fetcher = MagicMock()
        mock_fetcher.fetch.return_value = {
            'error': None, 'text_content': 'content', 'structured_data': {}, 'image_url': None
        }
        mock_fetcher_class.return_value = mock_fetcher
        mock_llm = MagicMock()
        mock_llm.parse.return_value = {
            'error': None,
            'data': {'name': 'Imported Recipe', 'ingredients': [], 'steps': [], 'categories': []},
            'raw_response': None
        }
        mock_llm_class.return_value = mock_llm
        mock_recipe = MagicMock()
        mock_recipe.id = 1
        mock_recipe.name = 'Imported Recipe'
        mock_builder = MagicMock()
        mock_builder.build.return_value = (mock_recipe, True)
        mock_builder_class.return_value = mock_builder
        request = self.factory.post('/data/recipe/import/', {'url': 'http://example.com/recipe'})
        request.session = {}
        response = recipe_import(request)
        self.assertEqual(response.status_code, 302)  # Redirect after success

    @patch('data.views.PageFetcher')
    @patch('data.views.LLMParser')
    def test_text_import_creates_recipes_without_fetching(self, mock_llm_class, mock_fetcher_class):
        from data.views import recipe_import
        mock_llm_class.return_value.parse.side_effect = [
            {'error': None, 'data': {'name': 'Suppe', 'ingredients': [], 'steps': ['Kochen.']}},
            {'error': None, 'data': {'name': 'Eintopf', 'ingredients': [], 'steps': ['Garen.']}},
        ]
        session = {'import_source_url': 'https://example.com/previous'}
        for text, name in [('Suppe\nKochen.', 'Suppe'), ('Eintopf\nGaren.', 'Eintopf')]:
            request = self.factory.post('/data/recipe/import/', {'raw_text': text})
            request.session = session
            response = recipe_import(request)
            self.assertEqual(response.status_code, 302)
            recipe = Recipe.objects.get(name=name)
            self.assertEqual(recipe.source, '')
            self.assertIn(f'/data/recipe/import/result/{recipe.pk}/', response.url)
            self.assertEqual(session['import_source_url'], '')

        self.assertEqual(Recipe.objects.filter(source='').count(), 2)
        mock_fetcher_class.assert_not_called()
        self.assertEqual(mock_llm_class.call_args_list[0].kwargs, {
            'content': 'Suppe\nKochen.', 'structured_data': {},
            'image_url': None, 'source_url': '',
        })

    @patch('data.views.PageFetcher')
    @patch('data.views.LLMParser')
    def test_text_import_parse_error_preserves_input(self, mock_llm_class, mock_fetcher_class):
        from data.views import recipe_import
        mock_llm_class.return_value.parse.return_value = {'error': 'LLM unavailable'}
        request = self.factory.post('/data/recipe/import/', {'raw_text': 'Suppe\nKochen.'})
        response = recipe_import(request)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Error parsing recipe: LLM unavailable')
        self.assertContains(response, 'Suppe\nKochen.')
        mock_fetcher_class.assert_not_called()
        self.assertFalse(Recipe.objects.filter(name='Suppe').exists())

    @patch('data.views.LLMParser')
    def test_text_import_without_recipe_data_preserves_input(self, mock_llm_class):
        from data.views import recipe_import
        mock_llm_class.return_value.parse.return_value = {'error': None, 'data': {}}
        response = recipe_import(self.factory.post('/data/recipe/import/', {'raw_text': 'Suppe'}))
        self.assertContains(response, 'did not return any recipe data')
        self.assertContains(response, 'Suppe')

    @patch('data.views.LLMParser')
    def test_text_import_without_name_preserves_input(self, mock_llm_class):
        from data.views import recipe_import
        mock_llm_class.return_value.parse.return_value = {'error': None, 'data': {'steps': ['Kochen.']}}
        response = recipe_import(self.factory.post('/data/recipe/import/', {'raw_text': 'Kochen.'}))
        self.assertContains(response, 'Invalid recipe data: Recipe name is required')
        self.assertContains(response, 'Kochen.')

    @patch('data.views.LLMParser')
    def test_invalid_text_does_not_parse(self, mock_llm_class):
        from data.views import recipe_import
        response = recipe_import(self.factory.post('/data/recipe/import/', {'raw_text': ' \n '}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'required')
        mock_llm_class.assert_not_called()

    @patch('data.views.PageFetcher')
    @patch('data.views.LLMParser')
    def test_text_import_client_result_has_no_source(self, mock_llm_class, mock_fetcher_class):
        mock_llm_class.return_value.parse.return_value = {
            'error': None,
            'data': {'name': 'Suppe', 'ingredients': [], 'steps': ['Kochen.']},
        }
        response = self.client.post('/data/recipe/import/', {'raw_text': 'Suppe\nKochen.'}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Suppe')
        self.assertContains(response, 'Kochen.')
        self.assertNotContains(response, 'Quelle:')
        mock_fetcher_class.assert_not_called()

    @patch('data.views.PageFetcher')
    @patch('data.views.LLMParser')
    def test_import_rejects_both_sources(self, mock_llm_class, mock_fetcher_class):
        response = self.client.post('/data/recipe/import/', {
            'url': 'https://example.com/recipe',
            'raw_text': 'Suppe\nKochen.',
        })
        self.assertContains(response, 'Bitte gib nur eine URL oder Rezepttext ein.')
        mock_llm_class.assert_not_called()
        mock_fetcher_class.assert_not_called()

    def test_result_view(self):
        from data.views import recipe_import_result
        recipe = Recipe.objects.create(
            name='Test Result Recipe', time=30, portions=4,
            teaser='A teaser', source='http://example.com'
        )
        request = self.factory.get(f'/data/recipe/import/result/{recipe.id}/')
        request.session = {'import_source_url': 'http://example.com'}
        response = recipe_import_result(request, recipe.id)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Test Result Recipe')
        self.assertContains(response, 'importiert')

    def test_result_view_nonexistent(self):
        from data.views import recipe_import_result
        request = self.factory.get('/data/recipe/import/result/99999/')
        with self.assertRaises(Http404):
            recipe_import_result(request, 99999)


class RecipeImportURITests(TestCase):
    """Tests for recipe import URL routing."""

    def test_import_url_exists(self):
        factory = RequestFactory()
        request = factory.get('/data/recipe/import/')
        from django.urls import resolve
        match = resolve('/data/recipe/import/')
        self.assertEqual(match.func.__name__, 'recipe_import')

    def test_result_url_exists(self):
        from django.urls import resolve
        match = resolve('/data/recipe/import/result/1/')
        self.assertEqual(match.func.__name__, 'recipe_import_result')
        self.assertEqual(match.kwargs['recipe_id'], 1)
