import sys
import json
from unittest.mock import patch, MagicMock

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
