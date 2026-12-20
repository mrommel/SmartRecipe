import sys
from unittest.mock import patch, MagicMock

from bs4 import BeautifulSoup
from django.test import TestCase, RequestFactory
from django.http import Http404

from data.models import (Recipe, RecipeBook, RecipeCategory, Ingredient, IngredientType,
                         RecipeBookRecipeRelation, RecipeCategoryRelation, RecipeIngredientRelation)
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

