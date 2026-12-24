"""Instruction texts corrected on 24 Dec 2026 (EL-D-022), global rows only.
Frozen, do not edit by hand. Read by revision elfix20261224.

"before" is the text the migrations up to condlist20261224 leave in a fresh
database (a test checks it). A row with any other text is not changed.
"""

# ruff: noqa: E501

# (id, bank_key, before, after)
TEXTS = [
    (
        '4fa63b23-f34b-5f13-b3f7-4d220bc306a1',
        'MBP-THO-02124-v1',
        'Sit upright on a chair. Close the right nostril and breathe in and out slowly through the left nostril.',
        'Sit upright on a chair. Close your right nostril and breathe in slowly through the left. Then close the left nostril and breathe out slowly through the right.',
    ),
    (
        'a077cd57-59b6-5555-90cb-230918075730',
        'MOB-SHO-00045-v1',
        'Lie on your back. Hold your affected wrist with your other hand and lift the arm up overhead, then lower slowly.',
        'Lie on your back. Hold your affected wrist with your other hand. Let that hand lift your arm slowly, only as far as is comfortable, then lower slowly.',
    ),
    (
        'c3ba5e63-6e8a-5101-b4bc-115f8e5f9e59',
        'MOB-SHO-00040-v1',
        'Lie on your back holding a stick with both hands. Use your good arm to lift the stick and your affected arm up overhead, then lower slowly.',
        'Lie on your back holding a stick with both hands. Let your good arm lift the stick and your affected arm slowly, only as far as comfortable, then lower slowly.',
    ),
    (
        'bfde0f5e-5d8f-5246-845c-8b547690f6a0',
        'MOB-SHO-00043-v1',
        'Sit at a table with your hand on a towel. Slide the towel forward along the table, leaning in to raise your arm, then slide back.',
        'Sit at a table with your hand on a towel. Slide the towel forward along the table, leaning in only as far as is comfortable, then slide back.',
    ),
    (
        '0ed4a010-2326-5d90-8322-d6d1df3780e0',
        'MOB-SHO-00060-v1',
        'Lie on your back, elbows bent at your sides, holding a stick. Push the stick with your good hand to turn your affected forearm outwards, then return.',
        'Lie on your back, elbows bent at your sides, holding a stick. Push with your good hand to turn the affected forearm outwards as far as is comfortable, then return.',
    ),
    (
        '705867ae-be84-41bd-a625-414bbeac4e7b',
        'STR-SHO-00463-v1',
        'Lean against a wall, slide down into a seated position, hold for 20 seconds, and slide back up.',
        'Stand facing a wall with your hands on it at shoulder height. Bend your elbows to lean in, then push back. Keep your body straight.',
    ),
    (
        'bca8b824-d9b9-53ec-b26d-5f6bd80436db',
        'MOB-KNE-00163-v1',
        'Lie on your back with a strap around your foot. Slide your heel towards your buttock, using the strap to help bend the knee, then straighten.',
        'Lie on your back with a strap around your foot. Slide your heel towards you, using the strap to help, only as far as is comfortable, then straighten.',
    ),
    (
        'be15f69e-fb15-5366-a7f0-830d71c642ba',
        'STR-KNE-00730-v1',
        'Sit upright on a firm chair, feet flat. Lean forward and push with your hands and legs to stand up, then sit down slowly.',
        'Sit upright on a firm chair, feet flat. Push with your hands and legs to stand up, then sit down slowly.',
    ),
    (
        '22f8e5fc-7302-5f8f-9177-1fa1fdc736d1',
        'MOB-ELB-00084-v1',
        'Sit upright on a chair. Bend your elbow fully, then straighten it fully.',
        'Sit upright on a chair. Bend your elbow as far as is comfortable, then straighten it as far as is comfortable.',
    ),
    (
        '73aba898-5b4f-594c-ae26-f2c14f5da821',
        'AER-WBD-01271-v1',
        'Walk indoors on a flat, clear surface. Keep a steady, comfortable pace, standing tall and swinging your arms.',
        'Walk indoors on a flat, clear surface. Keep a steady, comfortable pace and stand tall.',
    ),
    (
        '7d76bf5c-2403-519f-977a-fba251422d9b',
        'FUN-WBD-01143-v1',
        'Stand with elbow crutches. Move both crutches and your affected leg forward together, then step your other leg through.',
        'Stand with elbow crutches. Move both crutches and your affected leg forward together, putting only the allowed weight on it, then step your other leg through.',
    ),
    (
        'dc65a8f8-554c-6e67-4700-327ef07cdfec',
        'MOB-CER-00010-v1',
        'Stand tall. Slowly turn your head to look over one shoulder, then the other. Keep your chin level.',
        'Sit or stand tall. Slowly turn your head to look over one shoulder, then the other. Keep your chin level.',
    ),
    (
        '897944e0-e6b1-377a-92d4-4b8b7f491f62',
        'MOB-CER-00017-v1',
        'Stand tall, shoulders relaxed. Slowly tilt your ear towards your shoulder, then return. Repeat to the other side.',
        'Sit or stand tall, shoulders relaxed. Slowly tilt your ear towards your shoulder, then return. Repeat to the other side.',
    ),
    (
        'e29d16e1-b22e-ebfc-338b-d1a4f039c25f',
        'MOB-SHO-00057-v1',
        'Stand tall, elbow bent to 90 degrees and tucked at your side. Turn your forearm outward, keeping the elbow at your side, then return.',
        'Sit or stand tall, elbow bent to 90 degrees and tucked at your side. Turn your forearm outward, keeping the elbow at your side, then return.',
    ),
    (
        'b4d79af4-945b-5be8-a851-7cfd15d0b9bc',
        'NMC-SHO-00806-v1',
        'Stand tall, hand beside the same-side hip, palm facing back. Lift the arm diagonally across your body to above the opposite shoulder, turning the palm towards you. Lower slowly.',
        'Lie on your back, hand beside the same-side hip, palm facing back. Lift the arm diagonally across your body to above the opposite shoulder, turning the palm towards you. Lower slowly.',
    ),
    (
        'dfe8ba99-f9ba-5a3f-abc4-8e326acf4c6c',
        'MOB-WRH-00096-v1',
        'Sit with your forearm resting on a table, hand over the edge. Bend your wrist down, then up.',
        'Sit with your forearm resting on a table, hand over the edge. Bend your wrist down, then up, only as far as is comfortable.',
    ),
    (
        '48e579c4-4f6e-5284-b38f-75d42845f3f7',
        'MOB-WRH-00098-v1',
        'Sit at a table with your palms pressed together in front of your chest. Lower your hands slowly to bend your wrists back, then return.',
        'Sit at a table with your palms pressed together in front of your chest. Lower your hands slowly to bend your wrists back, then return. Stop at a mild pull.',
    ),
    (
        '9b4af8e6-13c7-561d-bc6e-3d238c688d8a',
        'NMC-SHO-00919-v1',
        'Stand facing a wall with your hands on it at shoulder height. Shift your weight side to side, then forward and back.',
        'Stand facing a wall with your hands on it at shoulder height. Shift your weight lightly side to side, then forward and back.',
    ),
    (
        '77865889-0793-5051-8e8c-5785ec8433a9',
        'FUN-WRH-01217-v1',
        'Sit upright at a table with therapy putty. Squeeze the putty firmly in your whole hand, then relax.',
        'Sit upright at a table with therapy putty. Squeeze the putty in your whole hand, then relax.',
    ),
]
