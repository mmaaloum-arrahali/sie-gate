"""Presentation boundary for technical tracker origins; factual comments remain editable."""
import re

_TRACKER = re.compile(r'ONELAW[_ ]TRACKER|LEYTON[_ ]TRACKER|SUIVI_OPERATIONNEL_PRIORITAIRE|RECENSEMENT_CF_DIC|CF_DIC_TA|CONTENTIEUX_IPBOX|RPC(?:_20\d{2})?_TRACKER', re.I)
_PRIVATE = {'source_name', 'source_sheet', 'source_row', 'raw_json', 'source_key',
            'stored_path', 'business_key', 'content_hash', 'source_file_id'}


def public_payload(value):
    if isinstance(value, list):
        return [public_payload(item) for item in value]
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key in _PRIVATE:
                continue
            if key == 'source_rows':
                out[key] = []
            elif key == 'source_count':
                out[key] = 0
            elif key in {'source','source_label','source_file','file'} and (key=='source' and value.get('source_kind')=='suivi' or isinstance(item,str) and _TRACKER.search(item) or value.get('source_record_id') and not value.get('document_id')):
                out[key] = ''
            elif key=='source_file_url' and isinstance(item,str) and item.startswith(('/api/source-records/','/api/source-files/')):
                out[key] = ''
            else:
                out[key] = public_payload(item)
        return out
    if isinstance(value, str):
        return _TRACKER.sub('Commentaire de suivi', value)
    return value
