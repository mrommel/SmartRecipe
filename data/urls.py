#!/usr/bin/env python3

from django.urls import path, include
from django.urls import re_path
from rest_framework.routers import DefaultRouter

from . import views

# API Router (SRC-136)
router = DefaultRouter()
router.register(r'api/v1/books', views.RecipeBookViewSet, basename='recipebook')
router.register(r'api/v1/recipes', views.RecipeViewSet, basename='recipe')
router.register(r'api/v1/ingredients', views.IngredientViewSet, basename='ingredient')
router.register(r'api/v1/ingredient-types', views.IngredientTypeViewSet, basename='ingredienttype')
router.register(r'api/v1/categories', views.RecipeCategoryViewSet, basename='recipecategory')
router.register(r'api/v1/topics', views.RecipeTopicViewSet, basename='recipetopic')

urlpatterns = [
    #url(r'^ingredient_search', views.ingredient_search, name='data.views.ingredient_search'),
    #url(r'^receipts_by_ingredients', views.receipts_by_ingredients, name='data.views.receipts_by_ingredients'),

    path(r'', views.index, name='index'),
	path(r'index', views.index, name='index'),
    path(r'recipes/', views.recipes, name='data.views.recipes'),
    re_path(r'^recipe/(?P<recipe_id>\d+)/(?P<recipe_name>.+)\.html$', views.recipe, name='data.views.recipe'),
    path(r'categories/', views.categories, name='data.views.categories'),
    re_path(r'^category/(?P<category_id>\d+)/(?P<category_name>.+)\.html$', views.category, name='data.views.category'),
    path(r'topic/<int:topic_id>', views.topic, name='data.views.topic'),

    path(r'recipes_export/<int:book_id>', views.recipes_export, name='data.views.recipes_export'),
    path(r'export/<int:book_id>/recipes/', views.export, name='data.views.export'),

    # Recipe import (SRC-134)
    path(r'recipe/import/', views.recipe_import, name='data.views.recipe_import'),
    path(r'recipe/import/result/<int:recipe_id>/', views.recipe_import_result, name='data.views.recipe_import_result'),

    # API URLs
    path('', include(router.urls)),
]
