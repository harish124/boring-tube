from catalog.models import Category


def category_nav(request):
    """Every Category by name, for the chips row in the page header."""
    return {"nav_categories": Category.objects.order_by("name")}
