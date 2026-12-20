from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status

from data.models import Recipe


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

    def test_regular_user_without_model_permissions_cannot_write(self):
        self.client.force_authenticate(
            user=User.objects.create_user('reader', 'reader@example.com', 'password123')
        )

        response = self.client.get('/data/api/v1/recipes/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        response = self.client.post('/data/api/v1/recipes/', {'name': 'Not allowed'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.json()['status_code'], 403)
        self.assertFalse(Recipe.objects.filter(name='Not allowed').exists())

    def test_second_page_contains_remaining_recipes(self):
        for i in range(25):
            Recipe.objects.create(name=f'Recipe {i:02d}')

        response = self.client.get('/data/api/v1/recipes/', {'page': 2, 'ordering': 'name'})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 26)
        self.assertEqual(response.json()['previous'], 'http://testserver/data/api/v1/recipes/?ordering=name')
        self.assertIsNone(response.json()['next'])
        self.assertEqual(
            [item['name'] for item in response.json()['results']],
            [f'Recipe {i:02d}' for i in range(20, 25)] + ['Test Recipe'],
        )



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
