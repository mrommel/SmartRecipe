from unittest.mock import patch, MagicMock

from django.http import Http404
from django.test import TestCase, RequestFactory

from data.models import Recipe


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

    def test_result_page_links_to_admin_and_source_when_present(self):
        recipe = Recipe.objects.create(name='Imported Soup', step0='Simmer')
        session = self.client.session
        session['import_source_url'] = 'https://example.com/soup'
        session.save()

        response = self.client.get(f'/data/recipe/import/result/{recipe.pk}/')

        self.assertContains(response, 'Imported Soup')
        self.assertContains(response, 'Simmer')
        self.assertContains(response, f'/admin/data/recipe/{recipe.pk}/change/')
        self.assertContains(response, 'https://example.com/soup')

    def test_result_page_without_source_hides_source_link(self):
        recipe = Recipe.objects.create(name='Pasted Soup')

        response = self.client.get(f'/data/recipe/import/result/{recipe.pk}/')

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Quelle:')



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
