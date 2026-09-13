import sys
from unittest.mock import patch, MagicMock

from django.test import TestCase, RequestFactory
from django.http import Http404

from data.models import Recipe, RecipeTopic, RecipeCategory, Ingredient, IngredientType, RecipeBook, RecipeBookRecipeRelation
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
