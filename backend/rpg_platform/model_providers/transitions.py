"""Acknowledged model-only activation changes; no new dialogue or source replay."""
from ..conversation_models import Activate
from ..library import LibraryError


def apply_model(store,aid,body):
    client,command=str(body.client_id),str(body.command_id);expected=body.expected_selection.snapshot()
    with store.library.transaction() as db:
        known=db.execute('SELECT id FROM activations WHERE client_id=? AND command_id=?',(client,command)).fetchone()
        if known:
            value=store._activation(db,known[0])
            if value['config'].get('model_apply_from')!=aid or value['config'].get('model_selection')!=expected or value['selection_sequence']!=body.selection_sequence:raise LibraryError(409,'Model application command was already used for a different choice.')
            return store._public_activation(value)
        active=store._active(db,aid,client);models=store.model_settings
        choice=models.resolved(db,character_id=active['character_id'])
        if choice!=expected:raise LibraryError(409,'The saved model choice changed. Reload the model before applying it.')
        models.check_frozen(choice)
        config={**active['config'],'model':choice['model'],'model_selection':choice,'model_apply_from':aid}
        return store.activate(Activate(client_id=body.client_id,command_id=body.command_id,selection_sequence=body.selection_sequence,character_id=active['character_id'],conversation_id=active['conversation_id']),_db=db,_config=config)
