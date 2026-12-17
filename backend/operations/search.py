import unicodedata

from django.db.models import F, Func, Q, TextField

from inventory.authorization import public_found_items


def catalog_keyword_candidates(query, *, normalize=True):
    """Evaluate literal bilingual search against the existing public eligibility scope."""
    items = public_found_items()
    query = query.strip()
    if not query:
        return items.none()
    if normalize:
        query = unicodedata.normalize("NFC", query)
        items = items.alias(
            search_en=Func(F("publication_review__description_en"), function="normalize", output_field=TextField()),
            search_ml=Func(F("publication_review__description_ml"), function="normalize", output_field=TextField()),
        )
    else:
        items = items.alias(search_en=F("publication_review__description_en"), search_ml=F("publication_review__description_ml"))
    return items.filter(Q(search_en__icontains=query) | Q(search_ml__icontains=query))
