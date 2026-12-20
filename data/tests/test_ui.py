from bs4 import BeautifulSoup
from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.test import TestCase

from data.models import (Recipe, RecipeCategory, RecipeTopic, Ingredient,
                         RecipeCategoryRelation, RecipeTopicRelation, RecipeIngredientRelation)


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
                self.assertEqual(soup.select_one('link[rel="icon"]')['href'], '/static/data/images/favicon.ico')
                self.assertIsNotNone(soup.select_one('main#main-content'))
                self.assertIsNotNone(soup.select_one('meta[name="viewport"]'))
                self.assertNotIn('/media/None', response.content.decode())

        for path in ('/data/', '/data/recipes/', self.category.url(), self.topic.url()):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertContains(response, self.recipe.url())
                self.assertContains(response, 'Blueberry Cake')

        self.assertEqual(self.topic.url(), f'/data/topic/{self.topic.pk}')

    def test_favicon_uses_static_asset(self):
        self.assertIsNotNone(finders.find('data/images/favicon.ico'))
        self.assertRedirects(
            self.client.get('/favicon.ico'),
            '/static/data/images/favicon.ico',
            fetch_redirect_response=False,
        )

    def test_import_page_uses_shared_style(self):
        response = self.client.get('/data/recipe/import/')
        self.assertContains(response, '/static/data/css/site.css')
        self.assertContains(response, 'Recipe URL')

    def test_category_listing_links_to_root_and_child(self):
        child = RecipeCategory.objects.create(
            name='Cakes', parentRecipeCategory=self.category
        )

        response = self.client.get('/data/categories/')
        soup = BeautifulSoup(response.content, 'html.parser')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [link['href'] for link in soup.select('.category-card a')],
            [self.category.url(), child.url()],
        )
        self.assertEqual(len(soup.select('.category-card')), 1)

    def test_category_page_only_shows_recipes_in_that_category(self):
        other = Recipe.objects.create(name='Other recipe')
        RecipeCategoryRelation.objects.create(
            recipe=other, recipeCategory=RecipeCategory.objects.create(name='Dinner')
        )

        response = self.client.get(self.category.url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.recipe.url())
        self.assertContains(response, '1 Rezepte in dieser Kategorie')
        self.assertNotContains(response, other.url())

    def test_topic_page_shows_other_topics_in_sidebar(self):
        other = RecipeTopic.objects.create(name='Cooking')

        response = self.client.get(self.topic.url())
        soup = BeautifulSoup(response.content, 'html.parser')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [link['href'] for link in soup.select('.sidebar-links a')],
            [other.url()],
        )
        self.assertNotIn(self.topic.url(), [link['href'] for link in soup.select('.sidebar-links a')])

    def test_missing_public_details_return_404(self):
        for path in ('/data/recipe/99999/missing.html',
                     '/data/category/99999/missing.html',
                     '/data/topic/99999'):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)


class PublicEmptyStateTests(TestCase):
    def test_empty_recipe_and_category_listings(self):
        for path, message in (
            ('/data/recipes/', 'Noch keine Rezepte vorhanden.'),
            ('/data/categories/', 'Noch keine Kategorien vorhanden.'),
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertContains(response, message)
                self.assertNotContains(response, 'recipe-card')

    def test_empty_category_and_topic_pages(self):
        category = RecipeCategory.objects.create(name='Empty category')
        topic = RecipeTopic.objects.create(name='Empty topic')

        self.assertContains(
            self.client.get(category.url()),
            'In dieser Kategorie gibt es noch keine Rezepte.',
        )
        self.assertContains(
            self.client.get(topic.url()),
            'Zu diesem Thema gibt es noch keine Rezepte.',
        )
        self.assertContains(
            self.client.get(topic.url()),
            'Weitere Themen folgen bald.',
        )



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
