"""Shared local library and preferences for the Android and Windows hosts."""

def preferences(data):
    # The sample and personal editions share these preferences. Retain saved
    # IDs even if their library is temporarily unavailable or not installed yet.
    return dict(lang='en' if data.get('lang')=='en' else 'zh',
                layout='list' if data.get('layout')=='list' else 'grid',
                body=str(data.get('body','all')), sort=str(data.get('sort','default')),
                favorites=list(dict.fromkeys(r for r in data.get('favorites',[]) if isinstance(r,str) and r)))
