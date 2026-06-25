import json
from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin
from rest_framework_simplejwt.authentication import JWTAuthentication

class MobileJWTAuthenticationMiddleware(MiddlewareMixin):
    """
    Middleware that authenticates JWT tokens on any request that starts
    with /api/. If a valid token is present it sets `request.user` and
    disables CSRF enforcement. For invalid/expired tokens it returns
    a 401 JSON response. It also converts Django's default 302 login
    redirects for API calls into a 401 JSON response.
    """

    def _extract_auth_header(self, request):
        auth = None
        if hasattr(request, "headers"):
            auth = request.headers.get("Authorization")
        if not auth:
            auth = request.META.get("HTTP_AUTHORIZATION")
        return auth

    def process_request(self, request):
        auth_header = self._extract_auth_header(request)
        if auth_header and auth_header.startswith("Bearer "):
            try:
                jwt_authenticator = JWTAuthentication()
                auth_res = jwt_authenticator.authenticate(request)
                if auth_res is not None:
                    user, token = auth_res
                    request.user = user
                    # Bypass CSRF checks for JWT-authenticated API calls
                    request._dont_enforce_csrf_checks = True
                    return None
            except Exception as exc:
                # For API routes return a clear 401 JSON error.
                if request.path.startswith("/api/"):
                    return JsonResponse(
                        {"message": "Token tidak valid atau kedaluwarsa.", "error": str(exc)},
                        status=401,
                    )
        # If header missing or not a Bearer token, just continue.
        return None

    def process_response(self, request, response):
        # Convert Django's default 302 redirect for unauthenticated API
        # calls (e.g., to /login/) into a clean JSON 401 response.
        if request.path.startswith("/api/") and response.status_code == 302:
            location = response.get("Location", "")
            if "login" in location or "pilih-project" in location:
                return JsonResponse(
                    {"message": "Otentikasi diperlukan untuk mengakses resource ini."},
                    status=401,
                )
        return response
