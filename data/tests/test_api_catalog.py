from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework import status

from data.models import (Recipe, RecipeTopic, RecipeCategory, Ingredient, IngredientType,
                         RecipeBook, RecipeBookRecipeRelation, RecipeIngredientRelation,
                         RecipeCategoryRelation, RecipeTopicRelation)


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

    def test_book_detail_counts_only_its_recipes(self):
        recipe = Recipe.objects.create(name='In book')
        RecipeBookRecipeRelation.objects.create(recipeBook=self.book1, recipe=recipe)
        RecipeBookRecipeRelation.objects.create(
            recipeBook=self.book2, recipe=Recipe.objects.create(name='Elsewhere')
        )

        response = self.client.get(f'/data/api/v1/books/{self.book1.pk}/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['number_of_recipes'], 1)

    def test_book_create_rejects_missing_name(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.post('/data/api/v1/books/', {})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('name', response.json())
        self.assertEqual(RecipeBook.objects.count(), 2)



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

    def test_ingredient_detail_counts_linked_recipes(self):
        recipe = Recipe.objects.create(name='Pasta')
        RecipeIngredientRelation.objects.create(
            recipe=recipe, ingredient=self.ingredient, amount=1, amount_type='S'
        )

        response = self.client.get(f'/data/api/v1/ingredients/{self.ingredient.pk}/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['number_of_recipes'], 1)

    def test_ingredient_recipes_does_not_include_other_ingredients(self):
        linked = Recipe.objects.create(name='With flour')
        other = Recipe.objects.create(name='Without flour')
        RecipeIngredientRelation.objects.create(
            recipe=linked, ingredient=self.ingredient, amount=1, amount_type='G'
        )
        RecipeIngredientRelation.objects.create(
            recipe=other, ingredient=Ingredient.objects.create(name='Butter'),
            amount=1, amount_type='G',
        )

        response = self.client.get(f'/data/api/v1/ingredients/{self.ingredient.pk}/recipes/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item['id'] for item in response.json()], [linked.pk])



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

    def test_category_tree_nests_children_and_preserves_parent(self):
        response = self.client.get('/data/api/v1/categories/tree/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        roots = {item['name']: item for item in response.json()}
        self.assertEqual(set(roots), {'Geback', 'Italien'})
        self.assertEqual(roots['Geback']['children'][0]['name'], 'Kuchen')
        self.assertEqual(roots['Geback']['children'][0]['parent_id'], self.root_category.pk)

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
