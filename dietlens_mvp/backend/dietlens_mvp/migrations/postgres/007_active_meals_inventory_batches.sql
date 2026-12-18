CREATE TABLE IF NOT EXISTS active_meal_slots (
    reference_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    meal_date DATE NOT NULL,
    meal_slot TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    plan_version INTEGER NOT NULL,
    plan_item_id TEXT NOT NULL,
    effective_from TIMESTAMPTZ NOT NULL,
    effective_to TIMESTAMPTZ,
    eligibility_status TEXT NOT NULL DEFAULT 'eligible',
    payload JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS active_meal_slots_user ON active_meal_slots(user_id, meal_date, meal_slot);
CREATE UNIQUE INDEX IF NOT EXISTS active_meal_slots_current ON active_meal_slots(user_id, meal_date, meal_slot) WHERE effective_to IS NULL;

INSERT INTO active_meal_slots(reference_id,user_id,meal_date,meal_slot,plan_id,plan_version,plan_item_id,effective_from,effective_to,eligibility_status,payload)
SELECT p.plan_id || ':' || (item->>'item_id'),
       p.user_id,
       (item->>'meal_date')::date,
       item->>'meal_slot',
       p.plan_id,
       p.version,
       item->>'item_id',
       p.updated_at,
       NULL,
       'eligible',
       jsonb_build_object('reference_id',p.plan_id || ':' || (item->>'item_id'),
                          'user_id',p.user_id,
                          'meal_date',item->>'meal_date',
                          'meal_slot',item->>'meal_slot',
                          'plan_id',p.plan_id,
                          'plan_version',p.version,
                          'plan_item_id',item->>'item_id',
                          'effective_from',p.updated_at::text,
                          'effective_to',NULL,
                          'eligibility_status','eligible')
FROM plans p CROSS JOIN LATERAL jsonb_array_elements(p.payload->'items') AS item
WHERE p.status='confirmed'
ON CONFLICT(reference_id) DO NOTHING;

ALTER TABLE inventory_items DROP CONSTRAINT IF EXISTS inventory_items_user_id_ingredient_id_unit_key;
