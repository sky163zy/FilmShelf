"""Shared local library and preferences for the Android and Windows hosts."""

def preferences(data):
    # The sample and personal editions share these preferences. Retain saved
    # IDs even if their library is temporarily unavailable or not installed yet.
    return dict(lang='en' if data.get('lang')=='en' else 'zh',
                layout='list' if data.get('layout')=='list' else 'grid',
                body=str(data.get('body','all')), sort=str(data.get('sort','default')),
                favorites=list(dict.fromkeys(r for r in data.get('favorites',[]) if isinstance(r,str) and r)))


def merge_library(bundled, families, downloaded):
    """Build a complete replacement snapshot without mutating the active library."""
    rows = bundled.copy()
    cameras = {family: list(models) for family, models in families.items()}
    known = {m for group in cameras.values() for m in group}
    updated = ''
    if downloaded is not None:
        updated = downloaded['updated']
        if not isinstance(updated, str) or not isinstance(downloaded['rows'], list):
            raise ValueError('Invalid library')
        for item in downloaded['rows']:
            key = item['id']
            if not isinstance(key, str) or not key or not isinstance(item['settings'], dict):
                raise ValueError('Invalid recipe')
            row = dict(item, localPhoto=True)
            prior = bundled.get(key)
            if prior and prior.get('source') != row.get('source'):
                # A name collision must not reassign favorites to another article.
                continue
            if prior and prior.get('source') and not prior.get('original'):
                # Preserve the manually edited bilingual copy and notes. Only
                # downloaded recipe parameters and successfully saved photos win.
                for field in ('zh', 'zhText', 'enText', 'notesZH', 'notes'):
                    if field in prior:
                        row[field] = prior[field]
                if row.get('missingPhoto') and prior.get('photoID'):
                    row.update(photoID=prior['photoID'], photoURL=prior.get('photoURL',''),
                               localPhoto=False, missingPhoto=False)
            rows[key] = row
        for family, models in downloaded['cameras'].items():
            if not isinstance(models, list) or not all(isinstance(m, str) for m in models):
                raise ValueError('Invalid camera list')
            for model in models:
                if model not in known:
                    cameras.setdefault(family, []).append(model)
                    known.add(model)
    return rows, cameras, updated
