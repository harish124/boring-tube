from django.apps import AppConfig
from django.db.backends.signals import connection_created

from catalog.fuzzy import is_close_match

# FUZZY(query, title) takes two texts.
FUZZY_ARGUMENT_COUNT = 2


def _add_casefold(connection, **kwargs):
    """SQLite's LIKE ignores case for English letters only; CASEFOLD gives search every language's, FUZZY forgives typos."""
    if connection.vendor == "sqlite":
        connection.connection.create_function("CASEFOLD", 1, lambda text: text.casefold(), deterministic=True)
        connection.connection.create_function("FUZZY", FUZZY_ARGUMENT_COUNT, lambda query, title: is_close_match(query, title), deterministic=True)


class CatalogConfig(AppConfig):
    name = 'catalog'

    def ready(self):
        connection_created.connect(_add_casefold)
