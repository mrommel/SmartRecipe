from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework import status

from data.models import (Recipe, RecipeTopic, RecipeCategory, Ingredient, IngredientType,
                         RecipeBook, RecipeBookRecipeRelation, RecipeIngredientRelation,
                         RecipeCategoryRelation, RecipeTopicRelation)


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

    def test_recipe_steps_skip_blank_columns_without_renumbering(self):
        self.recipe.step1 = ''
        self.recipe.step2 = 'Serve'
        self.recipe.save()

        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.pk}/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['steps'], [
            {'index': 1, 'text': 'Ofen vorheizen'},
            {'index': 3, 'text': 'Serve'},
        ])

    def test_filter_by_minimum_time_and_portions(self):
        Recipe.objects.create(name='Quick snack', time=10, portions=1)

        response = self.client.get('/data/api/v1/recipes/', {'time_gte': 30, 'portions': 4})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item['name'] for item in response.json()['results']], ['Spatzenkuchen'])

    def test_by_ingredient_requires_all_requested_ingredients(self):
        butter = Ingredient.objects.create(name='Butter')
        RecipeIngredientRelation.objects.create(
            recipe=self.recipe, ingredient=butter, amount=50, amount_type='G'
        )
        partial = Recipe.objects.create(name='Only flour')
        RecipeIngredientRelation.objects.create(
            recipe=partial, ingredient=self.ingredient, amount=100, amount_type='G'
        )

        response = self.client.get('/data/api/v1/recipes/by_ingredient/', {
            'ingredient': f'{self.ingredient.pk},{butter.pk}',
        })

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item['id'] for item in response.json()], [self.recipe.pk])

    def test_recipe_actions_return_related_fields(self):
        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.pk}/ingredients/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()[0]['ingredient_name'], 'Mehl')
        self.assertEqual(response.json()[0]['quantity_str'], '200 g')

        response = self.client.get(f'/data/api/v1/recipes/{self.recipe.pk}/categories/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()[0]['category_name'], 'Kuchen')
        self.assertTrue(response.json()[0]['is_main'])

    def test_invalid_recipe_update_does_not_change_saved_fields(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.patch(f'/data/api/v1/recipes/{self.recipe.pk}/', {'name': 'x' * 51})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('name', response.json())
        self.assertEqual(response.json()['status_code'], 400)
        self.recipe.refresh_from_db()
        self.assertEqual(self.recipe.name, 'Spatzenkuchen')
