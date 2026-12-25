"""
Core API views and shared helpers for Krikbuzz Live.
"""

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(['GET'])
@permission_classes([AllowAny])
def health_check(request):
    """Return service health status."""
    return Response({'status': 'ok'})


def make_placeholder_view(app_name: str, message: str):
    """Create a simple placeholder DRF view for an app root endpoint."""

    @api_view(['GET'])
    @permission_classes([AllowAny])
    def _view(request):
        return Response({
            'app': app_name,
            'status': 'ready',
            'message': message,
        })

    _view.__name__ = f'{app_name}_placeholder'
    return _view
