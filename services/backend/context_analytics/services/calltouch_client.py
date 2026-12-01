from decimal import Decimal
from time import sleep

import requests
from django.core.management.base import CommandError


def fetch_page(url, params, journal):
    for attempt in range(3):
        sleep(0.25 if attempt == 0 else 2 ** attempt)
        try:
            response = requests.get(url, params=params, timeout=30, allow_redirects=False)
        except requests.RequestException:
            if attempt == 2:
                raise CommandError(f"{journal}: Calltouch connection failed.") from None
            continue
        if response.status_code not in (429, 500, 502, 503, 504):
            break
    if response.status_code != 200:
        raise CommandError(f"{journal}: Calltouch HTTP {response.status_code}.")
    try:
        data = response.json(parse_float=Decimal)
        total = data["recordsTotal"]
        if type(total) is not int or total < 0:
            raise ValueError
    except (KeyError, ValueError, TypeError):
        raise CommandError(f"{journal}: unexpected Calltouch response.") from None
    return data
