CREATE TABLE finishers (
    finisher_id TEXT PRIMARY KEY, finisher_name TEXT NOT NULL, hq_country TEXT NOT NULL
);
CREATE TABLE suppliers (
    supplier_id TEXT PRIMARY KEY, supplier_name TEXT NOT NULL, hq_country TEXT NOT NULL
);
CREATE TABLE factories (
    factory_id TEXT PRIMARY KEY,
    supplier_id TEXT NOT NULL REFERENCES suppliers,
    factory_name TEXT NOT NULL, address_line TEXT, city TEXT, country TEXT NOT NULL,
    UNIQUE (factory_id, supplier_id)
);
CREATE TABLE toys (
    toy_id TEXT NOT NULL, toy_name TEXT NOT NULL,
    finisher_id TEXT NOT NULL REFERENCES finishers,
    retail_price_cents BIGINT NOT NULL CHECK (retail_price_cents >= 0),
    units_per_year BIGINT NOT NULL CHECK (units_per_year >= 0),
    PRIMARY KEY (finisher_id, toy_id)
);
CREATE TABLE parts (
    part_id TEXT NOT NULL, part_name TEXT NOT NULL,
    supplier_id TEXT NOT NULL REFERENCES suppliers,
    factory_id TEXT NOT NULL,
    unit_cost_cents BIGINT NOT NULL CHECK (unit_cost_cents >= 0),
    PRIMARY KEY (part_id, factory_id),
    FOREIGN KEY (factory_id, supplier_id) REFERENCES factories (factory_id, supplier_id)
);
CREATE TABLE bill_of_materials (
    toy_id TEXT NOT NULL, part_id TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (toy_id, part_id)
);
CREATE TABLE supplier_flags (
    supplier_id TEXT PRIMARY KEY REFERENCES suppliers
);
