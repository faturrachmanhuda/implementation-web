import os

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def versioned_static(path):
    url = static(path)

    try:
        absolute_path = finders.find(path)
        if isinstance(absolute_path, (list, tuple)):
            absolute_path = absolute_path[0] if absolute_path else None

        if absolute_path:
            version = int(os.path.getmtime(absolute_path))
            separator = "&" if "?" in url else "?"
            return f"{url}{separator}v={version}"
    except OSError:
        pass

    return url
