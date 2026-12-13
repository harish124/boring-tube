"""Token-protected API for the Import job."""
from functools import wraps

from django.http import JsonResponse

from catalog.models import Category, ImportToken

BEARER_PREFIX = "Bearer "
# HTTP "Unauthorized": the status the Import job treats as "stop and create a new token".
HTTP_UNAUTHORIZED = 401


def require_import_token(view):
    """Reuse on every API view: missing, wrong or expired Import tokens get 401."""

    @wraps(view)
    def guarded(request, *args, **kwargs):
        header = request.headers.get("Authorization", "")
        secret = header.removeprefix(BEARER_PREFIX) if header.startswith(BEARER_PREFIX) else ""
        if not ImportToken.is_valid(secret):
            return JsonResponse({"error": "invalid or expired import token"}, status=HTTP_UNAUTHORIZED)
        return view(request, *args, **kwargs)

    return guarded


@require_import_token
def categories(request):
    return JsonResponse({"categories": list(Category.objects.values_list("name", flat=True))})
