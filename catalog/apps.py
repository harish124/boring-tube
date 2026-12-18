from django.apps import AppConfig
from django.db.backends.signals import connection_created

from catalog.fuzzy import match_count

# MATCH_COUNT(query, title) takes two texts.
MATCH_COUNT_ARGUMENT_COUNT = 2


def _add_casefold(connection, **kwargs):
    """SQLite's LIKE ignores case for English letters only; CASEFOLD gives search every language's, MATCH_COUNT forgives typos."""
    if connection.vendor == "sqlite":
        connection.connection.create_function("CASEFOLD", 1, lambda text: text.casefold(), deterministic=True)
        connection.connection.create_function("MATCH_COUNT", MATCH_COUNT_ARGUMENT_COUNT, match_count, deterministic=True)


class CatalogConfig(AppConfig):
    name = 'catalog'

    def ready(self):
        connection_created.connect(_add_casefold)
