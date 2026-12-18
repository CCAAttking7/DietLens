CREATE TABLE active_meal_slots (
    reference_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    meal_date TEXT NOT NULL,
    meal_slot TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    plan_version INTEGER NOT NULL,
    plan_item_id TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    eligibility_status TEXT NOT NULL DEFAULT 'eligible',
    payload TEXT NOT NULL
);
CREATE INDEX active_meal_slots_user ON active_meal_slots(user_id, meal_date, meal_slot);
CREATE UNIQUE INDEX active_meal_slots_current ON active_meal_slots(user_id, meal_date, meal_slot) WHERE effective_to IS NULL;
INSERT INTO active_meal_slots(reference_id,user_id,meal_date,meal_slot,plan_id,plan_version,plan_item_id,effective_from,effective_to,eligibility_status,payload)
SELECT p.plan_id || ':' || json_extract(item.value,'$.item_id'), p.user_id,
       json_extract(item.value,'$.meal_date'), json_extract(item.value,'$.meal_slot'), p.plan_id,
       p.version, json_extract(item.value,'$.item_id'), p.updated_at, NULL, 'eligible',
       json_object('reference_id',p.plan_id || ':' || json_extract(item.value,'$.item_id'),
                   'user_id',p.user_id,'meal_date',json_extract(item.value,'$.meal_date'),
                   'meal_slot',json_extract(item.value,'$.meal_slot'),'plan_id',p.plan_id,
                   'plan_version',p.version,'plan_item_id',json_extract(item.value,'$.item_id'),
                   'effective_from',p.updated_at,'effective_to',NULL,'eligibility_status','eligible')
FROM plans p, json_each(p.payload,'$.items') AS item
WHERE p.status='confirmed';

CREATE TABLE inventory_items_batches (
    inventory_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    ingredient_id TEXT NOT NULL,
    unit TEXT NOT NULL,
    version INTEGER NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
INSERT INTO inventory_items_batches SELECT inventory_id,user_id,ingredient_id,unit,version,payload,created_at,updated_at FROM inventory_items;
DROP TABLE inventory_items;
ALTER TABLE inventory_items_batches RENAME TO inventory_items;
CREATE INDEX inventory_items_user ON inventory_items(user_id, ingredient_id, unit, updated_at);
