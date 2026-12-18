from django.apps import AppConfig
from django.db.backends.signals import connection_created


def _add_casefold(connection, **kwargs):
    """SQLite's LIKE ignores case for English letters only; this gives search every language's."""
    if connection.vendor == "sqlite":
        connection.connection.create_function("CASEFOLD", 1, lambda text: text.casefold(), deterministic=True)


class CatalogConfig(AppConfig):
    name = 'catalog'

    def ready(self):
        connection_created.connect(_add_casefold)
