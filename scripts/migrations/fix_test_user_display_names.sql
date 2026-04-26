-- Fix auto-generated display names from test scripts
-- Updates users whose display_name starts with '3Layer' or matches their email prefix

BEGIN;

-- Generate proper display names from a name pool for test users
WITH numbered AS (
    SELECT id, ROW_NUMBER() OVER (ORDER BY created_at) AS rn
    FROM identity.users
    WHERE display_name LIKE '3Layer%'
       OR display_name LIKE '3layer%'
),
names(rn, first_name, last_name) AS (
    VALUES
    (1,'Alex','Rivera'), (2,'Jordan','Park'), (3,'Morgan','Lee'), (4,'Casey','Kim'),
    (5,'Taylor','Singh'), (6,'Riley','Chen'), (7,'Avery','Patel'), (8,'Quinn','Nguyen'),
    (9,'Sage','Martinez'), (10,'Drew','Thompson'), (11,'Blake','Anderson'), (12,'Reese','Wilson'),
    (13,'Skyler','Brown'), (14,'Dakota','Garcia'), (15,'Finley','Davis'), (16,'Rowan','Lopez'),
    (17,'Hayden','Hall'), (18,'Emery','Young'), (19,'Kendall','King'), (20,'Peyton','Wright'),
    (21,'Harley','Scott'), (22,'Remy','Green'), (23,'Tatum','Adams'), (24,'Lennox','Baker'),
    (25,'Phoenix','Nelson'), (26,'Marlowe','Hill'), (27,'Ellis','Moore'), (28,'Sutton','Clark'),
    (29,'Oakley','Lewis'), (30,'Wren','Walker'), (31,'Shiloh','Allen'), (32,'Arden','Robinson'),
    (33,'Briar','Turner'), (34,'Indigo','Phillips'), (35,'Linden','Campbell'), (36,'Soren','Parker'),
    (37,'Zephyr','Evans'), (38,'Cove','Edwards'), (39,'Alder','Collins'), (40,'Hollis','Stewart'),
    (41,'Raven','Sanchez'), (42,'Onyx','Morris'), (43,'Vesper','Rogers'), (44,'Cypress','Reed'),
    (45,'Arbor','Cook'), (46,'Lark','Morgan'), (47,'Fern','Bell'), (48,'Ash','Murphy'),
    (49,'Ivy','Bailey'), (50,'Sage','Rivera')
)
UPDATE identity.users u
SET display_name = n.first_name || ' ' || n.last_name,
    updated_at = NOW()
FROM numbered num
JOIN names n ON n.rn = num.rn
WHERE u.id = num.id;

COMMIT;
