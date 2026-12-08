"""Remove newer fields when constructing genuinely pre-27 package fixtures."""
import json
from rpg_platform.model_providers.packages import TABLES

def without_model_configuration(rows):
    for table in TABLES:rows.pop(table,None)
    for character in rows.get('characters',[]):character.pop('automatic_expression',None)
    def old(value):
        if isinstance(value,dict):return {k:old(v) for k,v in value.items() if k!='model_selection'}
        if isinstance(value,list):return [old(v) for v in value]
        return value
    for items in rows.values():
        for row in items:
            for key,value in row.items():
                if key.endswith('_json') and value is not None:row[key]=json.dumps(old(json.loads(value)))
    return rows
