"""What Homeward sells. Every item, price and rating here is made up.

To add an item, write one line under its category. Drawing names are in static/art.js.
"""

import re
from dataclasses import asdict, dataclass

STOCK = 40  # what each item starts with, unless FEW says otherwise


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str
    price: int
    was: int  # 0 if it was never dearer
    stars: float
    ratings: int
    art: str
    colors: tuple[str, ...]
    blurb: str
    facts: tuple[str, ...]
    sizes: tuple[str, ...]  # empty if it comes in one size
    final_sale: bool
    stock: int


# id, name, Kannada, Hindi, colour behind the items, the item on its sign
CATEGORIES = [
    ("electronics", "Electronics", "ಎಲೆಕ್ಟ್ರಾನಿಕ್ಸ್", "इलेक्ट्रॉनिक्स", "#d5dcf3", "over-ear-headphones"),
    ("kitchen", "Kitchen", "ಅಡುಗೆಮನೆ", "रसोई", "#f8d6ba", "electric-kettle"),
    ("home", "Home", "ಮನೆ", "घर", "#f3e2ae", "desk-lamp"),
    ("furniture", "Furniture", "ಪೀಠೋಪಕರಣ", "फ़र्नीचर", "#ddd2e8", "armchair"),
    ("clothing", "Clothing", "ಉಡುಪು", "कपड़े", "#f4cbc5", "rain-jacket"),
    ("shoes-bags", "Shoes and bags", "ಶೂ ಮತ್ತು ಬ್ಯಾಗ್", "जूते और बैग", "#c9dfeb", "canvas-backpack"),
    ("sports", "Sports", "ಕ್ರೀಡೆ", "खेल", "#cfe5cd", "city-bicycle"),
    ("care", "Personal care", "ಆರೈಕೆ", "देखभाल", "#f3d0de", "rose-perfume"),
    ("books", "Books and study", "ಪುಸ್ತಕಗಳು", "किताबें", "#e5d8c0", "desk-globe"),
    ("toys", "Toys", "ಆಟಿಕೆಗಳು", "खिलौने", "#fbe08f", "teddy-bear"),
    ("pantry", "Pantry", "ದಿನಸಿ", "किराना", "#ecd3b4", "wild-honey"),
    ("festive", "Festive", "ಹಬ್ಬ", "त्योहार", "#22305f", "paper-lantern"),
]

# name, price, price before, stars, ratings, drawing, colours, one line, three facts
GOODS = {
    "electronics": [
        ("Wireless earphones", 2499, 3999, 4.3, 2140, "earbuds", "#f7f8fc #ffc527", "Music and calls, in a case that charges them.", "30 hours with the case|Splash proof|USB-C"),
        ("Over-ear headphones", 3299, 4999, 4.4, 1730, "headphones", "#e8573f #ffc527", "Soft pads that keep the music in.", "40 hours on one charge|Folds flat|Works with a cable too"),
        ("Smart watch", 12499, 15999, 4.4, 980, "watch", "#2f6bd0 #ffc527", "Counts steps, sleep and heartbeats.", "7 days on one charge|Safe for swimming|Works with most phones"),
        ("Smartphone, 128 GB", 18999, 22999, 4.2, 5310, "phone", "#6d5fd0 #ffb45e", "A bright screen and a battery that lasts the day.", "6.5 inch screen|50 MP camera|5,000 mAh battery"),
        ("Tablet, 10 inch", 16999, 19999, 4.1, 870, "tablet", "#3a7ae0 #ffcf8a", "For films, notes and long train rides.", "10 inch screen|64 GB storage|13 hours of video"),
        ("Laptop, 14 inch", 54990, 64990, 4.5, 640, "laptop", "#5b63a8 #f3a66d", "Light enough to carry every day.", "1.3 kg|16 GB memory, 512 GB storage|12 hours away from a plug"),
        ("Bluetooth speaker", 1799, 2499, 4.3, 3020, "speaker", "#1f8a8a #ffc527", "Small, loud and happy outdoors.", "12 hours of music|Rain proof|Pairs with a second one"),
        ("Power bank, 20,000 mAh", 1499, 1999, 4.2, 4410, "powerbank", "#34427a #ffc527", "Fills a phone four times.", "20,000 mAh|Two ports|340 g"),
        ("Fast charger, 33 W", 699, 999, 4.4, 6120, "charger", "#f7f8fc #ffc527", "Half a battery in 30 minutes.", "33 W|USB-C|Cable in the box"),
        ("Mechanical keyboard", 3499, 4499, 4.6, 760, "keyboard", "#2b3560 #ffc527 #e8573f", "Every key clicks.", "Works with or without a cable|Lights under the keys|84 keys"),
        ("Wireless mouse", 799, 1199, 4.3, 3890, "mouse", "#c9d2e8 #e8573f", "Quiet clicks and a good grip.", "One battery lasts a year|Three speeds|75 g"),
        ("Instant camera", 6499, 7999, 4.5, 420, "camera", "#fff4d9 #e8573f", "Prints the photo while you wait.", "10 sheets in the box|Built-in flash|Fixed focus"),
        ("Game controller", 2999, 3999, 4.4, 1150, "gamepad", "#3c4a86 #ffc527 #e8573f", "For the sofa or the desk.", "Wireless|20 hours on one charge|Works with PC and phone"),
    ],
    "kitchen": [
        ("Electric kettle", 1899, 2799, 4.4, 3480, "kettle", "#e8573f #ffc527", "Boils a litre in four minutes.", "1.5 litres|Switches itself off|Steel inside"),
        ("Mixer grinder", 4299, 5999, 4.3, 2210, "mixer", "#cf2a20 #ffc527", "Chutney, batter and dry spices.", "750 W|Three steel jars|2 year warranty"),
        ("Pressure cooker", 2350, 2999, 4.5, 4120, "cooker", "#d5dcec #e8573f", "Dal in three whistles.", "5 litres|Works on induction|Hard steel"),
        ("Coffee maker", 3150, 3999, 4.2, 890, "coffeemaker", "#2b3560 #ffc527", "Six cups at the press of a button.", "0.9 litres|Keeps it warm for 2 hours|Washable filter"),
        ("Steel bottle", 899, 1199, 4.6, 7230, "bottle", "#1f8a8a #ffc527", "Cold for a day, hot for half of one.", "750 ml|Does not leak|Fits a cup holder"),
        ("Tiffin carrier", 749, 999, 4.5, 2670, "tiffin", "#d5dcec #ffc527", "Three boxes, one handle, no spills.", "Three 350 ml boxes|Steel|Safe in a dishwasher"),
        ("Frying pan", 1099, 1599, 4.2, 1980, "pan", "#e8573f #ffc527", "Eggs slide right off.", "26 cm|Works on induction|Cool handle"),
        ("Masala box", 649, 899, 4.7, 3340, "masala", "#d5dcec #e8573f", "Seven spices under one lid.", "Seven bowls|Steel|Two small spoons"),
        ("Chai glasses, set of 6", 399, 599, 4.6, 5120, "chai", "#c9783a #ffc527", "The ones from the station stall.", "150 ml each|Toughened glass|Safe in a dishwasher"),
        ("Two-slice toaster", 1699, 2199, 4.3, 1060, "toaster", "#7fb2c9 #ffc527", "Brown on both sides, every time.", "Seven settings|Tray for the crumbs|700 W"),
        ("Knife set", 1249, 1799, 4.4, 940, "knives", "#cf9556 #e8573f", "Four sharp knives in a wooden block.", "Four knives|Hard steel|Block included"),
        ("Ceramic mug", 349, 0, 4.7, 2890, "mug", "#ffc527 #e8573f", "Holds a proper amount of tea.", "350 ml|Safe in a microwave|Made by hand in Khurja"),
    ],
    "home": [
        ("Desk lamp", 1599, 2199, 4.5, 1840, "desklamp", "#cf2a20 #ffc527", "Warm light that bends where you need it.", "Three levels of light|USB-C|Metal arm"),
        ("Cotton bedsheet", 1299, 1999, 4.3, 5230, "bedsheet", "#2f6bd0 #fff4d9", "Block printed, for a double bed.", "Double, with two pillow covers|100% cotton|Wash cold"),
        ("Station clock", 999, 1499, 4.6, 1270, "clock", "#1b2240 #e8372c", "The kind you check while running.", "30 cm|Silent|One AA battery"),
        ("Table fan", 2199, 2799, 4.2, 1690, "fan", "#7fb2c9 #ffc527", "Three speeds and very little noise.", "40 cm blades|Turns from side to side|55 W"),
        ("Cushion covers, set of 2", 599, 899, 4.4, 2050, "cushion", "#1f8a8a #ffc527", "Hand-stitched, with a hidden zip.", "40 by 40 cm|Cotton|Wash cold"),
        ("Money plant", 449, 0, 4.5, 1410, "plant", "#e8573f #ffc527", "Grows in water, soil and bad light.", "25 cm tall|Clay pot included|Water once a week"),
        ("Handwoven rug", 2899, 3999, 4.6, 530, "rug", "#cf2a20 #ffc527", "Woven on a hand loom in Mirzapur.", "120 by 180 cm|Wool and cotton|Same on both sides"),
        ("Soy candle", 499, 699, 4.5, 980, "candle", "#f3a66d #fff4d9", "Smells of jasmine after rain.", "40 hours|Soy wax|Glass jar"),
        ("Laundry basket", 899, 1199, 4.3, 760, "basket", "#cf9556 #2f6bd0", "Cane outside, cotton inside.", "45 litres|Two handles|Lining comes out"),
        ("Round mirror", 1999, 2699, 4.4, 610, "mirror", "#ffc527 #d5dcec", "Makes a small room look bigger.", "50 cm|Brass-coloured frame|Screws included"),
    ],
    "furniture": [
        ("Office chair", 14999, 19999, 4.4, 720, "officechair", "#2f6bd0 #1b2240", "Holds your back through a long day.", "Seat and arms move|Mesh back|Holds 120 kg"),
        ("Study table", 8499, 10999, 4.3, 480, "table", "#cf9556 #a56f38", "Room for a laptop, a lamp and tea.", "120 by 60 cm|Two drawers|Sheesham wood"),
        ("Bookshelf", 6999, 8999, 4.5, 390, "bookshelf", "#a56f38 #ffc527", "Four shelves for about 90 books.", "180 cm tall|Fixes to the wall|Tools included"),
        ("Bean bag", 2499, 3499, 4.2, 1630, "beanbag", "#e8573f #ffc527", "Sit down. Good luck getting up.", "Filled and ready|Cover comes off|Double stitched"),
        ("Floor lamp", 3299, 4299, 4.4, 350, "floorlamp", "#fff4d9 #ffc527", "Soft light for a reading corner.", "150 cm|Linen shade|Foot switch"),
        ("Bedside table", 3799, 4999, 4.3, 440, "sidetable", "#cf9556 #a56f38", "One drawer and a shelf for the book.", "45 cm tall|Solid mango wood|Comes built"),
        ("Armchair", 17999, 22999, 4.6, 210, "armchair", "#1f8a8a #ffc527", "Deep seat, high arms.", "Cotton cover|Oak legs|Comes built"),
        ("Folding stool", 999, 1499, 4.1, 870, "stool", "#ffc527 #a56f38", "Opens for guests, folds behind a door.", "45 cm tall|Holds 100 kg|1.8 kg"),
    ],
    "clothing": [
        ("Rain jacket", 1999, 2999, 4.4, 1520, "jacket", "#ffc527 #1b2240", "Dry in a Bengaluru monsoon.", "Sealed seams|Folds into its pocket|S to XXL"),
        ("Cotton T-shirt", 499, 799, 4.2, 9410, "tee", "#2f6bd0 #ffc527", "Plain, soft and hard to wear out.", "180 g cotton|Does not shrink|S to XXL"),
        ("Linen shirt", 1499, 2199, 4.3, 1870, "shirt", "#eef3fb #2f6bd0", "Cool in April, better with creases.", "100% linen|Regular fit|S to XXL"),
        ("Block-print kurta", 1299, 1999, 4.5, 2380, "kurta", "#1f8a8a #ffc527", "Printed by hand in Jaipur.", "Cotton|Side pockets|S to XXL"),
        ("Handloom saree", 3999, 5499, 4.7, 640, "saree", "#a3245a #ffc527", "Silk and cotton with a gold border.", "5.5 metres|Blouse piece included|Woven in Ilkal"),
        ("Straight jeans", 1799, 2599, 4.3, 3140, "jeans", "#2f4f93 #ffc527", "Straight cut, no fuss.", "A little stretch|Five pockets|28 to 40"),
        ("Pullover hoodie", 1599, 2299, 4.5, 2760, "hoodie", "#6d5fd0 #ffc527", "Warm enough for the night train.", "Brushed cotton|Front pocket|S to XXL"),
        ("Wool scarf", 699, 999, 4.4, 830, "scarf", "#cf2a20 #ffc527", "Long enough to go around twice.", "180 cm|Soft wool|Hand wash"),
        ("Cotton cap", 399, 599, 4.1, 1940, "cap", "#1b2240 #ffc527", "Keeps the sun off your eyes.", "One size|Metal clasp|Washable"),
        ("Ankle socks, 5 pairs", 349, 499, 4.3, 6020, "socks", "#e8573f #ffc527", "A pair for each working day.", "Cotton|Soft heel|Sizes 6 to 11"),
    ],
    "shoes-bags": [
        ("Running shoes", 3499, 4999, 4.4, 2830, "runner", "#e8573f #ffc527", "Light, springy and easy on the knees.", "240 g each|Breathes well|Sizes 5 to 12"),
        ("Canvas backpack", 2199, 2999, 4.6, 1920, "backpack", "#c98a2b #2f4f93", "Room for a laptop and lunch.", "24 litres|Fits a 15 inch laptop|Water runs off"),
        ("Canvas sneakers", 1799, 2499, 4.3, 3560, "sneaker", "#cf2a20 #ffffff", "Go with everything.", "Cotton canvas|Rubber sole|Sizes 5 to 12"),
        ("Kolhapuri sandals", 1199, 1699, 4.5, 1110, "sandal", "#a4572a #ffc527", "Leather, stitched by hand.", "Made in Kolhapur|Soften with wear|Sizes 5 to 11"),
        ("Cabin suitcase", 4999, 6999, 4.4, 1340, "suitcase", "#1f8a8a #ffc527", "Rolls straight and fits overhead.", "38 litres|Four wheels|Number lock"),
        ("Cotton tote", 599, 799, 4.5, 2210, "tote", "#fff4d9 #2f6bd0", "Carries more than it looks.", "15 litres|Inside pocket|Washable"),
        ("Leather wallet", 899, 1299, 4.3, 2470, "wallet", "#8a4b28 #ffc527", "Slim, with room for eight cards.", "Real leather|Eight cards|Coin pocket"),
        ("Sunglasses", 1299, 1899, 4.2, 1580, "sunglasses", "#1b2240 #3a7ae0", "Easy on the eyes in May.", "Blocks UV|Light frame|Hard case included"),
        ("Folding umbrella", 649, 899, 4.4, 3910, "umbrella", "#2f6bd0 #ffc527", "One button, and the rain is not your problem.", "Holds in strong wind|28 cm folded|Dries fast"),
        ("Duffel bag", 1899, 2699, 4.3, 720, "duffel", "#34427a #ffc527", "For a weekend or a cricket kit.", "35 litres|Shoe pocket|Strap comes off"),
    ],
    "sports": [
        ("Yoga mat", 999, 1499, 4.5, 3270, "yogamat", "#6d5fd0 #ffc527", "Does not slip, even when you do.", "6 mm thick|183 cm long|Strap included"),
        ("Cricket bat", 2799, 3499, 4.4, 1290, "bat", "#dfb06d #cf2a20", "Kashmir willow with a wide middle.", "Full size|1.2 kg|Ball included"),
        ("Football", 899, 1199, 4.3, 2140, "football", "#ffffff #1b2240", "Match size, ready for a muddy pitch.", "Size 5|Stitched by hand|Pump included"),
        ("Dumbbells, 2 x 5 kg", 1999, 2499, 4.6, 1760, "dumbbell", "#34427a #ffc527", "Do not roll away.", "Two of 5 kg|Rubber coated|Six flat sides"),
        ("Skipping rope", 299, 449, 4.2, 4080, "rope", "#e8573f #ffc527", "A gym that fits in a pocket.", "3 metres, can be cut|Fast bearings|Foam handles"),
        ("Badminton racket", 1399, 1899, 4.4, 1510, "racket", "#2f6bd0 #ffc527", "Light head, quick wrist.", "85 g|Strung and ready|Three shuttles included"),
        ("Cycling helmet", 1699, 2299, 4.5, 690, "helmet", "#ffc527 #1b2240", "Wear it on every ride.", "Fits 54 to 61 cm|18 vents|260 g"),
        ("Carrom board", 2299, 2999, 4.6, 580, "carrom", "#a56f38 #cf2a20", "Settles family arguments.", "81 cm|Coins and striker included|Smooth ply"),
        ("City bicycle", 13499, 16999, 4.3, 310, "bicycle", "#cf2a20 #ffc527", "Upright, steady and quick to stop.", "Seven gears|Bell and basket hook|15 kg"),
    ],
    "care": [
        ("Hair dryer", 1299, 1799, 4.2, 1640, "dryer", "#a3245a #ffc527", "Dry hair in five minutes.", "1,600 W|Cool button|Long cord"),
        ("Beard trimmer", 1199, 1699, 4.3, 2950, "trimmer", "#34427a #ffc527", "Twenty lengths, one dial.", "90 minutes on one charge|Washable|USB-C"),
        ("Sandalwood soap, 4 bars", 249, 320, 4.6, 5810, "soap", "#e0a96d #ffc527", "Made in Mysuru, smells like it.", "Four bars of 100 g|Sandalwood oil|Mild on skin"),
        ("Neem face wash", 229, 299, 4.2, 4370, "facewash", "#8fcfa6 #2f8f5b", "Clean skin without the tight feeling.", "150 ml|No soap|For every day"),
        ("Coconut hair oil", 199, 249, 4.5, 7640, "oil", "#f2e3b3 #2f8f5b", "Cold pressed in Kerala.", "250 ml|Nothing added|Glass bottle"),
        ("Sunscreen, SPF 50", 449, 599, 4.3, 3190, "sunscreen", "#ffb13b #ffffff", "No white marks left behind.", "SPF 50|80 ml|Stays on when you sweat"),
        ("Rose perfume", 899, 1299, 4.4, 1220, "perfume", "#e58fa8 #ffc527", "Fresh roses, not grandma's cupboard.", "50 ml|Lasts six hours|Glass bottle"),
        ("Electric toothbrush", 1599, 2199, 4.4, 1880, "toothbrush", "#7fb2c9 #ffffff", "Tells you when two minutes are up.", "Three weeks on one charge|Two brush heads|Three modes"),
    ],
    "books": [
        ("The Last Train to Mysuru", 349, 499, 4.6, 1430, "novel", "#22305f #ffc527", "A mystery that starts on platform 6.", "312 pages|Paperback|In English"),
        ("The Weekday Kitchen", 599, 799, 4.5, 870, "cookbook", "#e8573f #fff4d9", "80 dinners from things you already have.", "80 recipes|Hardback|Photos on every page"),
        ("Pocket atlas", 699, 899, 4.4, 520, "atlas", "#1f8a8a #ffc527", "Every country, and the railways too.", "160 maps|2026 edition|Fits a coat pocket"),
        ("Ruled notebooks, set of 3", 299, 399, 4.5, 6340, "notebooks", "#e8573f #ffc527 #2f6bd0", "Thick paper that ink stays on.", "Three of 160 pages|A5|Lies flat"),
        ("Fountain pen", 799, 1199, 4.6, 940, "pen", "#1f6f6f #ffc527", "Makes slow writing worth it.", "Fine nib|Blue ink included|Metal body"),
        ("Desk globe", 1499, 1999, 4.5, 610, "globe", "#3a7ae0 #ffc527", "Spin it and pick a holiday.", "20 cm|Metal stand|2026 borders"),
        ("Watercolour set", 649, 899, 4.4, 1150, "paints", "#fff4d9 #cf2a20", "Twelve colours and a good brush.", "12 colours|One brush|Metal box"),
        ("Sketchbook", 399, 549, 4.5, 1720, "sketchbook", "#1b2240 #ffc527", "Heavy paper for pencil and ink.", "100 sheets|A4|Pencil included"),
        ("Desk calendar 2027", 249, 0, 4.3, 460, "calendar", "#cf2a20 #ffc527", "Twelve railway bridges, one a month.", "15 by 20 cm|Public holidays marked|Room for notes"),
    ],
    "toys": [
        ("Wooden train set", 1499, 1999, 4.8, 1360, "toytrain", "#cf2a20 #ffc527 #2f6bd0", "Of course we sell trains.", "30 pieces|Beech wood|From 3 years"),
        ("Teddy bear", 799, 1099, 4.7, 2540, "teddy", "#c98a4b #ffc527", "Good at listening.", "40 cm|Washable|From birth"),
        ("Building blocks", 999, 1399, 4.6, 1890, "blocks", "#e8573f #ffc527 #2f6bd0", "Two hundred pieces, no instructions.", "200 pieces|Storage box|From 4 years"),
        ("Puzzle cube", 299, 449, 4.4, 3720, "cube", "#e8573f #ffc527 #2f6bd0", "Six colours and one bad evening.", "Turns fast|57 mm|From 6 years"),
        ("Paper kite", 149, 199, 4.3, 2110, "kite", "#cf2a20 #ffc527", "Ready for Sankranti.", "60 cm|100 m of string|Bamboo frame"),
        ("Racing car", 399, 549, 4.4, 1680, "car", "#cf2a20 #ffc527", "Pull it back and let go.", "Metal body|12 cm|From 3 years"),
        ("Chess set", 899, 1299, 4.7, 1020, "chess", "#fff4d9 #1b2240", "Folds up with the pieces inside.", "30 cm board|Magnets under each piece|Sheesham wood"),
        ("Rubber duck", 199, 249, 4.8, 3050, "duck", "#ffc527 #e8573f", "Floats. Squeaks. Does not judge.", "9 cm|Safe to chew|From birth"),
    ],
    "pantry": [
        ("Filter coffee, 500 g", 449, 549, 4.7, 4290, "coffee", "#7a4526 #ffc527", "Roasted in Chikkamagaluru.", "80% coffee, 20% chicory|Ground for a steel filter|Best within 3 months"),
        ("Assam tea, 500 g", 329, 399, 4.5, 6180, "tea", "#cf2a20 #ffc527", "Strong enough for milk and sugar.", "Loose leaf|About 200 cups|Tin you can keep"),
        ("Basmati rice, 5 kg", 749, 899, 4.4, 5470, "rice", "#fff4d9 #2f6bd0", "Long grains that stay apart.", "Aged for a year|5 kg|From Punjab"),
        ("Wild honey", 399, 499, 4.6, 2320, "honey", "#f0a31c #ffc527", "From the forests of Coorg.", "500 g|Never heated|Glass jar"),
        ("Almonds, 500 g", 549, 699, 4.5, 3660, "almonds", "#c98a4b #ffc527", "Whole, crisp and unsalted.", "500 g|Unsalted|Bag closes again"),
        ("Dark chocolate, 3 bars", 299, 390, 4.6, 2840, "chocolate", "#5b3420 #ffc527", "70% cocoa from Idukki.", "Three bars of 60 g|70% cocoa|No milk"),
        ("Mango pickle", 219, 269, 4.7, 4950, "pickle", "#d9781e #ffc527", "Sharp, hot and gone by Friday.", "400 g|Mustard oil|No colour added"),
        ("Cow ghee, 1 litre", 699, 799, 4.6, 3380, "ghee", "#f2b01e #fff4d9", "Slow cooked and grainy.", "1 litre|From cow's milk|Keeps for 9 months"),
    ],
    "festive": [
        ("Festival lights", 799, 1299, 4.3, 2460, "lights", "#ffc527 #ff7a59 #6fb7ff", "Ten metres of small warm lamps.", "100 lamps|Eight patterns|Safe outdoors"),
        ("Clay diyas, set of 12", 199, 399, 4.7, 3890, "diya", "#c8623a #ffc527", "Made by hand, no two alike.", "Set of 12|Cotton wicks included|Use again and again"),
        ("Paper lantern", 249, 499, 4.5, 1070, "lantern", "#ff7a59 #ffc527", "Hang it by the door.", "30 cm|Folds flat|Bulb not included"),
        ("Rangoli colours, 10 jars", 179, 299, 4.4, 1580, "rangoli", "#ff5fa2 #ffc527 #38c6c0", "Bright powder that sweeps up easily.", "Ten colours|80 g each|Washes off"),
        ("Marigold garland", 149, 249, 4.2, 930, "garland", "#ff9a1f #ffc527", "Cloth flowers that never wilt.", "1.5 metres|Cloth|Set of two"),
        ("Gift card, ₹500", 500, 0, 4.8, 2010, "giftcard", "#cf2a20 #ffc527", "For the person who has everything.", "Sent by email|Valid for a year|Works on every item"),
    ],
}

LETTERS, SHOES = ("S", "M", "L", "XL", "XXL"), tuple(str(n) for n in range(5, 13))
SIZES = {
    "rain-jacket": LETTERS, "cotton-t-shirt": LETTERS, "linen-shirt": LETTERS, "block-print-kurta": LETTERS, "pullover-hoodie": LETTERS,
    "straight-jeans": tuple(str(n) for n in range(28, 41, 2)), "running-shoes": SHOES, "canvas-sneakers": SHOES, "kolhapuri-sandals": SHOES[:7],
}
FEW = {"handloom-saree": 3, "carrom-board": 2, "armchair": 4, "paper-lantern": 5, "instant-camera": 0}
FINAL_SALE = {"festive"}  # clearance and gift cards. The policy, the item page and the order all say so

# Words people search with that no name or description here contains.
ALSO = {
    "electronics": "gadget", "kitchen": "cooking, utensils", "home": "decor, bedroom, living room", "furniture": "room, sit, office",
    "clothing": "clothes, wear, fashion", "shoes-bags": "footwear, luggage, travel", "sports": "fitness, gym, exercise, game",
    "care": "beauty, skin, hair, grooming", "books": "stationery, reading, school, exam", "toys": "gift for children, kids, play, game",
    "pantry": "food, grocery, snack, breakfast", "festive": "Diwali, Christmas, decoration, party, gift",
}

# Things that belong together. An item page offers the two that follow it in its group.
SETS = [
    "electric-kettle assam-tea-500-g chai-glasses-set-of-6 ceramic-mug two-slice-toaster",
    "coffee-maker filter-coffee-500-g ceramic-mug dark-chocolate-3-bars",
    "mixer-grinder masala-box mango-pickle cow-ghee-1-litre",
    "pressure-cooker basmati-rice-5-kg masala-box cow-ghee-1-litre",
    "frying-pan knife-set the-weekday-kitchen",
    "steel-bottle tiffin-carrier canvas-backpack folding-umbrella",
    "wild-honey almonds-500-g assam-tea-500-g",
    "smartphone-128-gb fast-charger-33-w power-bank-20-000-mah wireless-earphones",
    "tablet-10-inch over-ear-headphones fast-charger-33-w sketchbook",
    "laptop-14-inch wireless-mouse mechanical-keyboard canvas-backpack",
    "smart-watch running-shoes skipping-rope",
    "bluetooth-speaker game-controller bean-bag",
    "instant-camera sunglasses folding-umbrella",
    "desk-lamp study-table office-chair ruled-notebooks-set-of-3",
    "fountain-pen ruled-notebooks-set-of-3 desk-calendar-2027 desk-globe",
    "cotton-bedsheet cushion-covers-set-of-2 bedside-table table-fan",
    "handwoven-rug armchair floor-lamp soy-candle",
    "station-clock round-mirror money-plant bookshelf",
    "bookshelf the-last-train-to-mysuru pocket-atlas",
    "laundry-basket cotton-bedsheet folding-stool",
    "watercolour-set sketchbook paper-kite",
    "rain-jacket folding-umbrella cabin-suitcase",
    "cotton-t-shirt straight-jeans canvas-sneakers cotton-cap",
    "linen-shirt straight-jeans leather-wallet",
    "block-print-kurta kolhapuri-sandals handloom-saree rose-perfume",
    "pullover-hoodie wool-scarf ankle-socks-5-pairs",
    "duffel-bag cricket-bat football",
    "cotton-tote sunglasses cotton-cap",
    "yoga-mat dumbbells-2-x-5-kg skipping-rope steel-bottle",
    "badminton-racket cotton-t-shirt running-shoes",
    "city-bicycle cycling-helmet steel-bottle",
    "carrom-board chess-set puzzle-cube",
    "hair-dryer coconut-hair-oil rose-perfume",
    "beard-trimmer sandalwood-soap-4-bars neem-face-wash",
    "sunscreen-spf-50 neem-face-wash electric-toothbrush",
    "wooden-train-set building-blocks racing-car teddy-bear rubber-duck",
    "festival-lights clay-diyas-set-of-12 paper-lantern rangoli-colours-10-jars marigold-garland",
    "gift-card-500 dark-chocolate-3-bars teddy-bear",
]


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _items() -> dict[str, Item]:
    made = {}
    for category, rows in GOODS.items():
        for name, price, was, stars, ratings, art, colors, blurb, facts in rows:
            slug = _slug(name)
            made[slug] = Item(slug, name, category, price, was, stars, ratings, art, tuple(colors.split()), blurb,
                              tuple(facts.split("|")), SIZES.get(slug, ()), category in FINAL_SALE, FEW.get(slug, STOCK))
    return made


ITEMS = _items()
BY_NAME = {item.name: item for item in ITEMS.values()}


def for_shop() -> dict:
    """The whole shop window, in the shape the pages use."""
    return {
        "categories": [dict(zip(("id", "name", "kn", "hi", "tint", "sign"), row, strict=True)) for row in CATEGORIES],
        "items": [{k: v for k, v in asdict(item).items() if k != "stock"} for item in ITEMS.values()],
    }


TINT = {row[0]: row[4] for row in CATEGORIES}


def picture(product: str | None) -> dict | None:
    """What a page needs to draw one item."""
    item = ITEMS.get(product or "")
    return item and {"art": item.art, "colors": item.colors, "tint": TINT[item.category]}


def goes_with(product: str) -> list[str]:
    """Two items that suit this one."""
    group = next((g.split() for g in SETS if product in g.split()), [])
    place = group.index(product) if group else 0
    return (group[place + 1 :] + group[:place])[:2]


def search_rows() -> list[tuple[dict, str]]:
    """What the search index holds for each item, and the text it is found by."""
    names = {row[0]: row[1] for row in CATEGORIES}
    return [({"item": i.id, "category": i.category}, f"{i.name}. {i.blurb} {names[i.category]}. {', '.join(i.facts)}. {ALSO[i.category]}.")
            for i in ITEMS.values()]
