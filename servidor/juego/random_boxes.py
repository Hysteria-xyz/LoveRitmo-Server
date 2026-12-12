"""Tablas de premios y paquetes de las cajas X-mas Box (1422..1433) para los 6 cuerpos."""
import random

# Cajas individuales por cuerpo (eRelavieType=RandBox en generalitemtable.slk).
XMAS_BOX_BODIES = {
    1422: "Form_00_Male",
    1423: "Form_02_Male",
    1424: "Form_03_Male",
    1425: "Form_01_Female",
    1426: "Form_02_Female",
    1427: "Form_03_Female",
}

# Paquetes (limit_single_quantity > 1 con ServerSendSN apuntando al objeto real).
PACK_ITEMS = {
    1428: (1422, 11),  # X-mas Box M (10+1)
    1429: (1423, 11),  # X-mas Box M3 (10+1)
    1430: (1424, 11),  # X-mas Box M4 (10+1)
    1431: (1425, 11),  # X-mas Box F2 (10+1)
    1432: (1426, 11),  # X-mas Box F3 (10+1)
    1433: (1427, 11),  # X-mas Box F4 (10+1)
    255: (244, 6),     # Super Beat(5+1) -> Super poder beat x6
    256: (244, 13),    # Super Beat(10+3) -> Super poder beat x13
    257: (245, 6),     # Super Exp(5+1) -> Super poder Envolven x6
    258: (245, 13),    # Super Exp(10+3) -> Super poder Envolven x13
    259: (246, 6),     # Doble poder(5+1) -> Super doble poder x6
    260: (246, 13),    # Doble poder(10+3) -> Super doble poder x13
    352: (351, 6),     # Love Power (5+1) -> Super Love Power x6
    353: (351, 13),    # Love Power (10+3) -> Super Love Power x13
    265: (262, 25),    # Parate! Pang! (20+5) -> Parate! Pang! x25
    486: (485, 5),     # Beso frances (5) -> Beso frances x5
    15: (21, 1),       # Enviar Mensaje -> Enviar Mensaje x1
    1157: (1057, 6), 1158: (1057, 13), 1159: (1057, 27),
    1160: (1058, 6), 1161: (1058, 13), 1162: (1058, 27),
    1163: (1059, 6), 1164: (1059, 13), 1165: (1059, 27),
    1166: (1060, 6), 1167: (1060, 13), 1168: (1060, 27),
    1169: (1061, 6), 1170: (1061, 13), 1171: (1061, 27),
    1172: (1062, 6), 1173: (1062, 13), 1174: (1062, 27),
    1175: (1063, 6), 1176: (1063, 13), 1177: (1063, 27),
    1178: (866, 6), 1179: (866, 13), 1180: (866, 27),
    1181: (867, 6), 1182: (867, 13), 1183: (867, 27),
    1184: (868, 6), 1185: (868, 13), 1186: (868, 27),
}

ATTEND_BOX_BODIES = {
    622: "Male",
    621: "Female",
}
ATTEND_MAIL_TITLE = b"Premio de asistencia"
ATTEND_MAIL_TEXT = b"Premio obtenido de Premio de asistencia."
_EXTRA_BODY_ITEMS = {
    "Form_01_Male": ((1, 20, 5), (1, 21, 5), (1, 22, 5)),
    "Form_00_Female": ((1, 7, 5), (1, 8, 5), (1, 9, 5)),
}

# Pesos de duracion para ropa, accesorios, conjuntos y sala VIP: 1d, 7d, 30d, permanente.
DURATION_WEIGHTS = ((1, 45), (2, 30), (3, 18), (4, 7))

# (kind, sn, weight, timed)
_COMMON_REWARDS = (
    (8, 1406, 2, True),   # Festival de Navidad (sala VIP)
    (8, 255, 6, False),   # Super Beat(5+1)
    (8, 256, 3, False),   # Super Beat(10+3)
    (8, 257, 6, False),   # Super Exp(5+1)
    (8, 258, 3, False),   # Super Exp(10+3)
    (8, 259, 5, False),   # Doble poder(5+1)
    (8, 260, 2, False),   # Doble poder(10+3)
    (8, 352, 5, False),   # Love Power (5+1)
    (8, 353, 2, False),   # Love Power (10+3)
    (10, 57, 7, False),   # Corazones x50 (+7)
    (10, 120, 4, False),  # Corazones x100 (+20)
)

# Columnas: Luna de Hielo, Angel, Luna y Estrellas, Santa bag, Feliz Navidad~, Snowman beat,
# Chalina invernal, Decoracion invernal, Navidad Cabeza, Hombros, Espalda, Nariz, Set Rodolfo, Gorro invierno.
_BODY_REWARDS = {
    "Form_00_Male": (
        (7, 3933, 1), (7, 3935, 2), (7, 3941, 4), (7, 3947, 5), (7, 3953, 5), (7, 3959, 5), (7, 3965, 5),
        (7, 3971, 5), (7, 93, 5), (7, 94, 5), (7, 95, 5), (7, 97, 6), (9, 780, 4), (1, 12508, 5),
    ),
    "Form_02_Male": (
        (7, 3933, 1), (7, 3936, 2), (7, 3942, 4), (7, 3948, 5), (7, 3954, 5), (7, 3960, 5), (7, 3966, 5),
        (7, 3972, 5), (7, 3977, 5), (7, 3981, 5), (7, 3985, 5), (7, 3989, 6), (9, 781, 4), (1, 12509, 5),
    ),
    "Form_03_Male": (
        (7, 3933, 1), (7, 3937, 2), (7, 3943, 4), (7, 3949, 5), (7, 3955, 5), (7, 3961, 5), (7, 3967, 5),
        (7, 3973, 5), (7, 3978, 5), (7, 3982, 5), (7, 3986, 5), (7, 3990, 6), (9, 782, 4), (1, 12510, 5),
    ),
    "Form_01_Female": (
        (7, 3934, 1), (7, 3938, 2), (7, 3944, 4), (7, 3950, 5), (7, 3956, 5), (7, 3962, 5), (7, 3968, 5),
        (7, 3974, 5), (7, 108, 5), (7, 109, 5), (7, 110, 5), (7, 112, 6), (9, 783, 4), (1, 12511, 5),
    ),
    "Form_02_Female": (
        (7, 3934, 1), (7, 3939, 2), (7, 3945, 4), (7, 3951, 5), (7, 3957, 5), (7, 3963, 5), (7, 3969, 5),
        (7, 3975, 5), (7, 3979, 5), (7, 3983, 5), (7, 3987, 5), (7, 3991, 6), (9, 784, 4), (1, 12512, 5),
    ),
    "Form_03_Female": (
        (7, 3934, 1), (7, 3940, 2), (7, 3946, 4), (7, 3952, 5), (7, 3958, 5), (7, 3964, 5), (7, 3970, 5),
        (7, 3976, 5), (7, 3980, 5), (7, 3984, 5), (7, 3988, 5), (7, 3992, 6), (9, 785, 4), (1, 12513, 5),
    ),
}

MAIL_TITLE = b"X-mas Box"
MAIL_TEXT = b"Premio obtenido de X-mas Box."
PACKAGE_MAIL_TITLE = b"Paquete"
PACKAGE_MAIL_TEXT = b"Prendas obtenidas del paquete."

FASHION_PACKAGES = {
    1076: ((1, 12395), (1, 12400), (1, 12407), (1, 12411)),
    1077: ((1, 12395), (1, 12405), (1, 12407), (1, 12411)),
    1078: ((1, 12395), (1, 12406), (1, 12407), (1, 12411)),
    1079: ((1, 12396), (1, 12401), (1, 12410), (1, 12412)),
    1080: ((1, 12397), (1, 12402), (1, 12408), (1, 12412)),
    1081: ((1, 12398), (1, 12403), (1, 12409), (1, 12413)),
    1082: ((1, 12399), (1, 12404), (1, 12410), (1, 12414)),
    1083: ((1, 12425), (1, 12430), (1, 12435), (1, 12438)),
    1084: ((1, 12425), (1, 12433), (1, 12435), (1, 12438)),
    1085: ((1, 12425), (1, 12434), (1, 12435), (1, 12438)),
    1086: ((1, 12426), (9, 914), (1, 12439)),
    1087: ((1, 12427), (1, 12431), (1, 12436), (1, 12439)),
    1088: ((1, 12428), (9, 915), (1, 12440)),
    1089: ((1, 12429), (1, 12432), (1, 12437), (1, 12441)),
    1090: ((1, 12415), (1, 12416), (1, 12417), (1, 12418)),
    1091: ((1, 12442), (1, 12443), (1, 12444), (1, 12445)),
    1092: ((1, 12419), (1, 12420), (1, 12423), (1, 12424)),
    1093: ((1, 12419), (1, 12421), (1, 12423), (1, 12424)),
    1094: ((1, 12419), (1, 12422), (1, 12423), (1, 12424)),
    1095: ((1, 12446), (1, 12447), (1, 12450), (1, 12451)),
    1096: ((1, 12446), (1, 12448), (1, 12450), (1, 12451)),
    1097: ((1, 12446), (1, 12449), (1, 12450), (1, 12451)),
}


def is_xmas_box(sn):
    """Indica si el SN corresponde a una X-mas Box (1422..1427)."""
    return sn in XMAS_BOX_BODIES


def is_package_box(sn):
    """Indica si el SN corresponde a un paquete de moda ilimitado (1076..1097)."""
    return sn in FASHION_PACKAGES


def is_attend_box(sn):
    """Indica si el SN corresponde a una caja Premio de asistencia (621/622)."""
    return sn in ATTEND_BOX_BODIES


STARBOX_MAIL_TITLES = {
    247: b"Caja de plata",
    248: b"Caja rubi",
    249: b"Caja de oro",
    250: b"Caja platina",
    418: b"Random Mascota",
}
SHOP_BOX_MAIL_TITLE = b"Caja Sorpresa"
SHOP_BOX_MAIL_TEXT = b"Premio obtenido de la caja sorpresa."

_ALL_FORMS = (
    "Form_00_Male", "Form_01_Male", "Form_02_Male", "Form_03_Male",
    "Form_00_Female", "Form_01_Female", "Form_02_Female", "Form_03_Female",
)

_VIP_ROOMS = (
    (8, 111), (8, 157), (8, 176), (8, 183), (8, 192), (8, 359), (8, 367),
    (8, 424), (8, 444), (8, 479), (8, 704), (8, 763), (8, 979), (8, 1406),
)
_SKINS = ((8, 170), (8, 171), (8, 172), (8, 361), (8, 565), (8, 632))
_COUPONS = ((8, 389), (8, 390), (8, 491), (8, 492))
_EXP_ITEMS = ((8, 203), (8, 204), (8, 205), (8, 206), (8, 245))
_BEAT_ITEMS = ((8, 207), (8, 208), (8, 209), (8, 210), (8, 244))
_POWER_ITEMS = (
    (8, 244), (8, 245), (8, 246), (8, 351),
    (8, 255), (8, 256), (8, 257), (8, 258), (8, 259), (8, 260), (8, 352), (8, 353),
)
_EMOTION_ITEMS = (
    (8, 27), (8, 31), (8, 39), (8, 43), (8, 49), (8, 53), (8, 57),
    (8, 74), (8, 75), (8, 76), (8, 77), (8, 78), (8, 79), (8, 80),
)
_SPECIAL_POSES = ((8, 940), (8, 941), (8, 942), (8, 943), (8, 944))
_SPECIAL_DANCES = (
    (8, 524), (8, 525), (8, 526), (8, 527), (8, 653), (8, 654), (8, 655),
    (8, 717), (8, 718), (8, 1070), (8, 1071), (8, 1072), (8, 1073), (8, 1074), (8, 1075),
)
_COUPLE_ITEMS = (
    (8, 124), (8, 46), (8, 47), (8, 143), (8, 144), (8, 146), (8, 147),
    (8, 158), (8, 159), (8, 623), (8, 656), (8, 657), (8, 696), (8, 712),
    (8, 713), (8, 760), (8, 761), (8, 853), (8, 854), (8, 874), (8, 351),
)
_PET_SHEEP = {
    "Male": ((7, 2214, 10), (7, 2216, 10), (7, 2218, 5)),
    "Female": ((7, 2215, 10), (7, 2217, 10), (7, 2219, 5)),
}

# Cofre Dorado (866..868, 1178..1186): 4 alas doradas + salas VIP + boosts/items de randomboxmsg.slk.
_GOLDEN_WINGS = {
    "Form_00_Male": ((7, 3647), (7, 3653), (7, 3658), (7, 3664)),
    "Form_02_Male": ((7, 3648), (7, 3654), (7, 3660), (7, 3666)),
    "Form_03_Male": ((7, 3649), (7, 3655), (7, 3656), (7, 3662)),
    "Form_01_Female": ((7, 3644), (7, 3650), (7, 3659), (7, 3665)),
    "Form_02_Female": ((7, 3645), (7, 3651), (7, 3661), (7, 3667)),
    "Form_03_Female": ((7, 3646), (7, 3652), (7, 3657)),
}
_GOLDEN_VIPS = ((8, 192), (8, 444), (8, 979), (8, 479), (8, 157))
_GOLDEN_EXTRAS = ((8, 246), (8, 696), (8, 196), (8, 143), (8, 25), (8, 35), (8, 36))

# Alas Roses (1283..1286) y Alas Peacock (1287..1290): alas ilimitadas + 18 flores de jardin + boosts.
_LUCKY_WINGS = {
    1283: ("Form_01_Male", 3898, "Form_00_Female", 3901),
    1284: ("Form_00_Male", 3897, "Form_01_Female", 3902),
    1285: ("Form_02_Male", 3899, "Form_02_Female", 3903),
    1286: ("Form_03_Male", 3900, "Form_03_Female", 3904),
    1287: ("Form_01_Male", 3906, "Form_00_Female", 3909),
    1288: ("Form_00_Male", 3905, "Form_01_Female", 3910),
    1289: ("Form_02_Male", 3907, "Form_02_Female", 3911),
    1290: ("Form_03_Male", 3908, "Form_03_Female", 3912),
}
_LUCKY_FLOWERS = (
    (17, 35), (17, 36), (17, 40), (17, 43), (17, 49), (17, 50),
    (17, 51), (17, 52), (17, 53), (17, 54), (17, 55), (17, 56),
    (17, 60), (17, 61), (17, 62), (17, 69), (17, 76), (17, 82),
)
_LUCKY_BOOSTS = ((8, 35), (8, 351), (8, 245), (8, 205), (8, 209))

_HALLOWEEN_BODIES = {
    1321: "Form_00_Male", 1322: "Form_01_Male", 1323: "Form_02_Male", 1324: "Form_03_Male",
    1325: "Form_00_Female", 1326: "Form_01_Female", 1327: "Form_02_Female", 1328: "Form_03_Female",
}
_HALLOWEEN_EXTRAS = {
    "Form_00_Male": ((7, 2918), (7, 2926), (7, 3820), (9, 56), (9, 279), (9, 619)),
    "Form_01_Male": ((7, 15), (7, 2919), (7, 2927), (7, 3821), (9, 57)),
    "Form_02_Male": ((7, 2920), (7, 2928), (7, 3822), (9, 110)),
    "Form_03_Male": ((7, 2921), (7, 2929), (7, 3823), (9, 617)),
    "Form_00_Female": ((7, 2922), (7, 2930), (7, 3824), (9, 58), (9, 416), (9, 417)),
    "Form_01_Female": ((1, 7953), (1, 7954), (7, 2923), (7, 2931), (7, 3825), (9, 59), (9, 112), (9, 239), (9, 240), (9, 280), (9, 613)),
    "Form_02_Female": ((7, 2924), (7, 2932), (7, 3826), (9, 114), (9, 421)),
    "Form_03_Female": ((1, 7956), (1, 7957), (7, 2925), (7, 2933), (7, 3827), (9, 615)),
}

# Angel Box (1060..1062) y Demon Box (1057..1059) directamente desde randomboxmsg.slk (idx 25..167).
_DEMON_BOX_FORMS = {1057: "Form_00_Male", 1058: "Form_02_Male", 1059: "Form_03_Male"}
_ANGEL_BOX_FORMS = {1060: "Form_01_Female", 1061: "Form_02_Female", 1062: "Form_03_Female"}
_DEMON_EXTRAS = {
    "Form_00_Male": (
        (1, 8425), (7, 3223), (7, 3217), (1, 11495), (1, 10798), (1, 6137), (1, 8663),
        (7, 2909), (7, 2907), (7, 2917), (7, 2481), (7, 1747), (7, 1531), (7, 1327),
        (7, 1184), (7, 1191), (7, 1187), (7, 1103), (7, 804), (7, 960), (9, 736),
        (9, 384), (7, 910), (7, 2926), (7, 3560),
    ),
    "Form_02_Male": (
        (1, 5076), (1, 4106), (1, 8271), (1, 7474), (1, 6143), (1, 4296), (1, 10691),
        (7, 3118), (7, 2483), (7, 2915), (7, 1532), (7, 1251), (7, 1127), (7, 989),
        (7, 756), (7, 758), (1, 8269), (9, 489), (7, 3218), (7, 3224), (7, 912),
        (7, 3044), (7, 3561),
    ),
    "Form_03_Male": (
        (1, 8426), (1, 7241), (1, 4503), (1, 10813), (1, 6151), (1, 7831), (1, 10700),
        (7, 2484), (7, 3121), (7, 2904), (7, 2902), (7, 2916), (7, 1538), (7, 1536),
        (7, 1329), (7, 1303), (9, 737), (9, 365), (9, 385), (7, 3225), (7, 3219),
        (1, 7959), (7, 3093), (7, 3562),
    ),
}
_ANGEL_EXTRAS = {
    "Form_01_Female": (
        (1, 11107), (1, 4340), (1, 11247), (1, 10518), (7, 3468), (7, 2470), (7, 2486),
        (7, 2361), (7, 2257), (7, 642), (7, 1759), (7, 936), (7, 654), (7, 401),
        (7, 90), (9, 770), (9, 609), (9, 170), (9, 51), (7, 3031), (7, 1436),
        (7, 3220), (7, 3401), (7, 3393),
    ),
    "Form_02_Female": (
        (1, 3894), (1, 10024), (1, 3518), (1, 1743), (1, 8467), (7, 3469), (7, 3124),
        (7, 2706), (7, 2471), (7, 2487), (7, 2259), (7, 2365), (7, 1990), (7, 765),
        (9, 461), (7, 3032), (7, 3221), (7, 1559), (7, 1437), (7, 3111), (7, 2455),
        (7, 2727), (7, 2719),
    ),
    "Form_03_Female": (
        (1, 8424), (1, 10468), (1, 8924), (1, 7950), (1, 8928), (1, 8927), (7, 3470),
        (7, 3127), (7, 3112), (7, 2472), (7, 2488), (7, 2456), (7, 2370), (7, 2262),
        (7, 2194), (9, 406), (9, 483), (9, 576), (9, 629), (7, 3033), (7, 3222),
        (7, 1438), (7, 3341), (7, 3333),
    ),
}

_GENERAL_BOX_FIXED = (
    (8, 246), (8, 36), (8, 8), (8, 35), (8, 250),
    (8, 416), (8, 161), (8, 25), (8, 210), (8, 206),
    (8, 254), (8, 419),
)
_GENERAL_BOX_TIMED = ((8, 424), (8, 444), (8, 157))

_LETTER_SHIRT_RANGES = {
    "Form_02_Male": range(5709, 5735),
    "Form_03_Male": range(5735, 5761),
    "Form_00_Male": range(5761, 5787),
    "Form_02_Female": range(5787, 5813),
    "Form_03_Female": range(5813, 5839),
    "Form_01_Female": range(5839, 5865),
}
_ANIMAL_MASK1_RANGES = {
    "Form_00_Male": range(7563, 7581),
    "Form_02_Male": range(7581, 7599),
    "Form_03_Male": range(7599, 7617),
    "Form_01_Female": range(7617, 7635),
    "Form_02_Female": range(7635, 7653),
    "Form_03_Female": range(7653, 7671),
}
_SEA_MASK_RANGES = {
    "Form_00_Male": range(8144, 8154),
    "Form_02_Male": range(8154, 8164),
    "Form_03_Male": range(8164, 8174),
    "Form_01_Female": range(8174, 8184),
    "Form_02_Female": range(8184, 8194),
    "Form_03_Female": range(8194, 8204),
}
_ANIMAL_MASK2_RANGES = {
    "Form_00_Male": range(9181, 9195),
    "Form_02_Male": range(9195, 9209),
    "Form_03_Male": range(9209, 9223),
    "Form_01_Female": range(9223, 9237),
    "Form_02_Female": range(9237, 9251),
    "Form_03_Female": range(9251, 9265),
}
_ANIMAL_POLO_1 = {
    "Form_00_Male": ((1, 4143), (1, 4144), (1, 4674), (1, 4675), (1, 6380), (1, 11376)),
    "Form_02_Male": ((1, 4154), (1, 4155), (1, 4156), (1, 4683), (1, 4684), (1, 11738)),
    "Form_03_Male": ((1, 4692), (1, 4693), (1, 6400)),
    "Form_01_Female": ((1, 4163), (1, 4164), (1, 4647), (1, 4648), (1, 11401)),
    "Form_02_Female": ((1, 4176), (1, 4177), (1, 4178), (1, 4656), (1, 4657), (1, 11759)),
    "Form_03_Female": ((1, 4665), (1, 4666), (1, 4841)),
}
_ANIMAL_POLO_2 = {
    "Form_00_Male": ((1, 4473), (1, 4474), (1, 4478), (1, 4845), (1, 7100)),
    "Form_02_Male": ((1, 4481), (1, 4482), (1, 4486), (1, 4858), (1, 5447), (1, 5543)),
    "Form_03_Male": ((1, 4489), (1, 4490), (1, 4494), (1, 4862)),
    "Form_01_Female": ((1, 4449), (1, 4450), (1, 4454), (1, 4873), (1, 7124)),
    "Form_02_Female": ((1, 4457), (1, 4458), (1, 4462), (1, 4887), (1, 5467), (1, 5567)),
    "Form_03_Female": ((1, 4465), (1, 4466), (1, 4470), (1, 4890)),
}
_MEME_SHIRTS = {
    "Form_00_Male": tuple((1, s) for s in range(4070, 4091)),
    "Form_01_Female": tuple((1, s) for s in range(4049, 4070)),
}
_DISFRAZ_SETS = {
    "Form_02_Male": ((9, 71), (9, 97), (9, 210), (9, 211), (9, 212), (9, 217), (9, 218), (9, 447), (9, 558), (9, 839), (9, 844), (9, 850), (9, 873)),
    "Form_02_Female": ((9, 74), (9, 103), (9, 223), (9, 224), (9, 231), (9, 551), (9, 841), (9, 848), (9, 852)),
    "Form_00_Male": ((9, 15), (9, 26), (9, 38), (9, 89), (9, 105), (9, 209), (9, 241), (9, 264), (9, 534), (9, 843)),
    "Form_03_Male": ((9, 571), (9, 845)),
    "Form_01_Female": ((9, 29), (9, 62), (9, 106), (9, 202), (9, 243), (9, 573), (9, 846)),
    "Form_03_Female": ((9, 422), (9, 849)),
}
_CARNIVAL_MASK = {
    "Form_00_Male": 946, "Form_01_Male": 945, "Form_02_Male": 947,
    "Form_00_Female": 948, "Form_01_Female": 949, "Form_02_Female": 950,
}
_CARNIVAL_LUXURY = {
    "Form_00_Male": ((9, 736), (7, 2504), (7, 2696), (1, 2066), (1, 11640)),
    "Form_01_Male": ((7, 505), (1, 413), (1, 2765), (1, 2766)),
    "Form_02_Male": ((1, 11652), (9, 839), (9, 844)),
    "Form_03_Male": ((9, 737), (9, 845), (7, 3132)),
    "Form_00_Female": ((7, 948), (1, 471), (1, 472), (1, 473), (1, 7700)),
    "Form_01_Female": ((9, 43), (9, 504), (7, 2513), (7, 2704), (1, 831), (1, 3443), (1, 11714)),
    "Form_02_Female": ((9, 841), (9, 848)),
    "Form_03_Female": ((1, 7134), (9, 849)),
}
_LEVEL_BOX_POOLS = {
    467: ((0, 4800, 10, False, 1), (10, 1, 10, False, 1)),
    982: ((0, 4800, 10, False, 1), (10, 1, 10, False, 1)),
    468: ((0, 9600, 10, False, 1), (10, 2, 10, False, 1), (8, 245, 8, False, 1)),
    983: ((0, 9600, 10, False, 1), (10, 2, 10, False, 1), (8, 245, 8, False, 1)),
    469: ((0, 14400, 10, False, 1), (10, 4, 8, False, 1), (8, 245, 8, False, 1), (8, 7, 5, False, 1)),
    984: ((0, 14400, 10, False, 1), (10, 4, 8, False, 1), (8, 245, 8, False, 1), (8, 7, 5, False, 1)),
    470: ((0, 19200, 10, False, 1), (8, 389, 6, False, 1), (8, 7, 5, False, 1), (8, 259, 8, False, 1), (8, 124, 6, False, 1)),
    985: ((0, 19200, 10, False, 1), (8, 389, 6, False, 1), (8, 7, 5, False, 1), (8, 259, 8, False, 1), (8, 124, 6, False, 1)),
    471: ((0, 24000, 10, False, 1), (8, 389, 6, False, 1), (8, 417, 6, False, 1), (8, 259, 8, False, 1), (8, 124, 6, False, 1), (8, 8, 5, False, 1)),
    986: ((0, 24000, 10, False, 1), (8, 389, 6, False, 1), (8, 417, 6, False, 1), (8, 259, 8, False, 1), (8, 124, 6, False, 1), (8, 8, 5, False, 1)),
}
_HOTTIME_POOL = (
    (0, 50000, 10, False, 1),
    (8, 417, 8, False, 1),
    (8, 257, 8, False, 1),
    (8, 35, 8, False, 1),
    (8, 8, 6, False, 1),
)

SHOP_BOX_KINDS = {
    247: "silver", 248: "ruby", 249: "gold", 250: "platinum",
    186: "disfraz", 187: "meme", 193: "animal_polo1", 253: "animal_polo1", 266: "animal_polo2", 354: "tunic",
    211: "exp", 214: "exp", 212: "beat", 215: "beat",
    216: "emotion", 938: "special_pose", 1068: "special_dance", 1069: "special_dance",
    217: "general", 460: "coupon", 690: "general", 762: "hottime", 911: "carnival", 1000: "que_cofre", 1063: "general_box",
    467: "level_box", 468: "level_box", 469: "level_box", 470: "level_box", 471: "level_box",
    982: "level_box", 983: "level_box", 984: "level_box", 985: "level_box", 986: "level_box",
    218: "clothes_acc", 242: "clothes_acc", 996: "accessory", 998: "couple", 999: "violeta",
    232: "head", 237: "head", 308: "head", 302: "head",
    301: "letters", 427: "animal_mask1", 499: "sea_mask", 695: "animal_mask2",
    418: "pet",
    233: "tunic", 238: "tunic", 311: "tunic",
    234: "pants", 239: "pants", 309: "pants",
    235: "shoes", 240: "shoes", 310: "shoes",
    236: "accessory", 241: "accessory", 306: "accessory", 307: "accessory",
    243: "tops_pants", 435: "coupon", 459: "power", 494: "power", 995: "set", 997: "vip",
    866: "golden", 867: "golden", 868: "golden",
    1057: "demon", 1058: "demon", 1059: "demon",
    1060: "angel", 1061: "angel", 1062: "angel",
    **{sn: "wings" for sn in _LUCKY_WINGS},
    **{sn: "halloween" for sn in _HALLOWEEN_BODIES},
}


def is_shop_box(sn):
    """Indica si el SN corresponde a una Starbox o caja aleatoria de la tienda."""
    return sn in SHOP_BOX_KINDS


def _catalog_items(cat, kind, form=None, part=None, limit=80):
    items = [
        (entry["kind"], entry["sn"])
        for entry in cat.values()
        if entry["kind"] == kind
        and entry.get("sell")
        and entry.get("condition") != "Basic"
        and entry.get("dates") != "NoneDateType"
        and (form is None or entry.get("avatar_class") == form)
        and (part is None or entry.get("part") == part)
    ]
    return tuple(items[:limit])


def _for_form(mapping, form):
    """Entradas para `form`. Sin ellas no se recurre a otro cuerpo: el cliente no deja equipar esa ropa."""
    return mapping.get(form) or ()


def has_rewards(sn, cat=None, form=None):
    """Indica si la caja de tienda tiene algun premio que ese cuerpo pueda usar."""
    return bool(_shop_box_pool(sn, cat, form))


def _shop_box_pool(sn, cat=None, form=None):
    """Premios (kind, sn, weight, timed, fixed_dur) de la caja para ese cuerpo; vacio si no hay ninguno."""
    box_kind = SHOP_BOX_KINDS.get(sn)
    if box_kind is None:
        raise ValueError(f"Caja de tienda desconocida: {sn}")
    target_form = (
        _HALLOWEEN_BODIES.get(sn)
        or _DEMON_BOX_FORMS.get(sn)
        or _ANGEL_BOX_FORMS.get(sn)
        or (form if form in _ALL_FORMS else "Form_01_Female")
    )
    cat = cat or {}
    fallback_body = _BODY_REWARDS.get(target_form) or _EXTRA_BODY_ITEMS.get(target_form) or _BODY_REWARDS["Form_01_Female"]
    fallback_fashion = tuple((k, s) for k, s, _ in fallback_body)

    # Cada entrada del pool es (kind, sn, weight, timed, fixed_dur).
    pool = []

    def add_items(entries, weight, timed=True, fixed_dur=None):
        valid = [e for e in entries if e[0] in (0, 10, 17) or not cat or f"{e[0]}:{e[1]}" in cat]
        for k, s in (valid or entries[:2]):
            pool.append((k, s, weight, timed, fixed_dur))

    if box_kind in ("exp", "beat", "power", "emotion", "coupon"):
        src = {"exp": _EXP_ITEMS, "beat": _BEAT_ITEMS, "power": _POWER_ITEMS,
               "emotion": _EMOTION_ITEMS, "coupon": _COUPONS}[box_kind]
        add_items(src, 10, timed=False)
    elif box_kind == "special_pose":
        add_items(_SPECIAL_POSES, 10, timed=True)
    elif box_kind == "special_dance":
        add_items(_SPECIAL_DANCES, 10, timed=True)
    elif box_kind == "couple":
        add_items(_COUPLE_ITEMS, 10, timed=True)
        add_items(((8, 35), (8, 351)), 6, timed=False)
    elif box_kind == "vip":
        add_items(_VIP_ROOMS, 10, timed=True)
        add_items(_SKINS, 4, timed=True)
    elif box_kind == "pet":
        gender = "Male" if target_form.endswith("_Male") else "Female"
        for k, s, w in _PET_SHEEP[gender]:
            add_items(((k, s),), w, timed=True)
    elif box_kind == "level_box":
        pool.extend(_LEVEL_BOX_POOLS[sn])
    elif box_kind == "hottime":
        pool.extend(_HOTTIME_POOL)
    elif box_kind == "wings":
        _, m_sn, _, f_sn = _LUCKY_WINGS[sn]
        wing = (7, m_sn if target_form.endswith("_Male") else f_sn)
        add_items((wing,), 22, timed=False, fixed_dur=4)  # Alas ilimitadas segun tooltip
        add_items(_LUCKY_FLOWERS, 3, timed=False, fixed_dur=1)
        add_items(_LUCKY_BOOSTS, 4, timed=False, fixed_dur=1)
    elif box_kind == "golden":
        add_items(_for_form(_GOLDEN_WINGS, target_form), 12, timed=True)
        add_items(_GOLDEN_VIPS, 6, timed=True)
        add_items(_GOLDEN_EXTRAS, 5, timed=False)
    elif box_kind == "halloween":
        add_items(_for_form(_HALLOWEEN_EXTRAS, target_form), 18, timed=True)
        add_items(((8, 396), (8, 251)), 8, timed=True)
        add_items(((8, 35), (8, 259)), 4, timed=False)
    elif box_kind == "angel":
        add_items(_for_form(_ANGEL_EXTRAS, target_form), 16, timed=True)
    elif box_kind == "demon":
        add_items(_for_form(_DEMON_EXTRAS, target_form), 16, timed=True)
    elif box_kind == "general_box":
        add_items(_GENERAL_BOX_FIXED, 8, timed=False)
        add_items(_GENERAL_BOX_TIMED, 8, timed=True)
    elif box_kind == "carnival":
        mask_sn = _CARNIVAL_MASK.get(target_form)
        if mask_sn is not None:
            add_items(((7, mask_sn),), 12, timed=True)
        add_items(_for_form(_CARNIVAL_LUXURY, target_form) or _catalog_items(cat, 9, target_form) or fallback_fashion, 10, timed=True)
        add_items(((8, 182),), 8, timed=True)
    elif box_kind == "disfraz":
        add_items(_for_form(_DISFRAZ_SETS, target_form), 10, timed=False, fixed_dur=3)
    elif box_kind == "meme":
        add_items(_for_form(_MEME_SHIRTS, target_form), 10, timed=False, fixed_dur=2)
    elif box_kind == "animal_polo1":
        add_items(_for_form(_ANIMAL_POLO_1, target_form), 10, timed=True)
    elif box_kind == "animal_polo2":
        add_items(_for_form(_ANIMAL_POLO_2, target_form), 10, timed=True)
    elif box_kind == "letters":
        add_items(tuple((1, s) for s in _for_form(_LETTER_SHIRT_RANGES, target_form)), 10, timed=False, fixed_dur=2)
    elif box_kind == "animal_mask1":
        add_items(tuple((1, s) for s in _for_form(_ANIMAL_MASK1_RANGES, target_form)), 10, timed=False, fixed_dur=2)
    elif box_kind == "sea_mask":
        add_items(tuple((1, s) for s in _for_form(_SEA_MASK_RANGES, target_form)), 10, timed=False, fixed_dur=2)
    elif box_kind == "animal_mask2":
        add_items(tuple((1, s) for s in _for_form(_ANIMAL_MASK2_RANGES, target_form)), 10, timed=False, fixed_dur=2)
    elif box_kind in ("head", "tunic", "pants", "shoes"):
        part = {"head": "Head", "tunic": "Tunic", "pants": "Pants", "shoes": "Shoes"}[box_kind]
        add_items(_catalog_items(cat, 1, target_form, part=part) or fallback_fashion, 10, timed=True)
    elif box_kind == "tops_pants":
        add_items(_catalog_items(cat, 1, target_form, part="Tunic") or fallback_fashion, 5, timed=True)
        add_items(_catalog_items(cat, 1, target_form, part="Pants") or fallback_fashion, 5, timed=True)
    elif box_kind == "accessory":
        add_items(_catalog_items(cat, 7, target_form) or fallback_fashion, 10, timed=True)
    elif box_kind == "set":
        add_items(_catalog_items(cat, 9, target_form) or fallback_fashion, 10, timed=True)
    elif box_kind in ("clothes_acc", "violeta"):
        add_items(_catalog_items(cat, 1, target_form) or fallback_fashion, 5, timed=True)
        add_items(_catalog_items(cat, 7, target_form) or fallback_fashion, 5, timed=True)
        if box_kind == "violeta":
            add_items(_catalog_items(cat, 9, target_form) or fallback_fashion, 5, timed=True)
    elif box_kind in ("silver", "ruby", "gold", "platinum", "general", "que_cofre"):
        add_items(_catalog_items(cat, 1, target_form) or fallback_fashion, 4, timed=True)
        add_items(_catalog_items(cat, 7, target_form) or fallback_fashion, 4, timed=True)
        if box_kind in ("gold", "platinum", "general", "que_cofre"):
            add_items(_catalog_items(cat, 9, target_form) or fallback_fashion, 6, timed=True)
            add_items(_VIP_ROOMS, 5, timed=True)
        if box_kind in ("platinum", "que_cofre"):
            add_items(_for_form(_GOLDEN_WINGS, target_form), 6, timed=True)
            add_items(_SKINS, 8, timed=True)
            add_items(_COUPONS + ((8, 8), (8, 254)), 6, timed=False)
        add_items(((8, 35), (8, 36)) + _POWER_ITEMS[:6], 3, timed=False)
    return pool


def roll_shop_box(sn, cat=None, form=None, rng=None):
    """Elige un premio valido (kind, item_sn, duration) para cualquier Starbox o RandBox de tienda."""
    pool = _shop_box_pool(sn, cat, form)
    if not pool:
        raise ValueError(f"La caja {sn} no tiene premios para {form}")
    box_kind = SHOP_BOX_KINDS[sn]
    picker = rng or random
    reward_kind, reward_sn, _, timed, fixed_dur = picker.choices(pool, weights=[e[2] for e in pool], k=1)[0]
    if fixed_dur is not None:
        return reward_kind, reward_sn, fixed_dur
    if not timed:
        return reward_kind, reward_sn, 1
    dur_weights = {
        "silver": ((1, 55), (2, 30), (3, 12), (4, 3)),
        "ruby": ((1, 35), (2, 35), (3, 22), (4, 8)),
        "gold": ((1, 15), (2, 35), (3, 35), (4, 15)),
        "golden": ((1, 15), (2, 30), (3, 35), (4, 20)),
        "platinum": ((2, 25), (3, 45), (4, 30)),
    }.get(box_kind, DURATION_WEIGHTS)
    durations, weights = zip(*dur_weights)
    return reward_kind, reward_sn, picker.choices(durations, weights=weights, k=1)[0]


def roll_attend_box(sn, form=None, rng=None):
    """Elige un premio (kind, item_sn, duration) para la caja Premio de asistencia."""
    gender = ATTEND_BOX_BODIES.get(sn)
    if gender is None:
        raise ValueError(f"Caja de asistencia desconocida: {sn}")
    default_form = "Form_00_Male" if gender == "Male" else "Form_01_Female"
    target_form = form if form and form.endswith("_" + gender) else default_form
    body_entries = _BODY_REWARDS.get(target_form) or _EXTRA_BODY_ITEMS.get(target_form) or _BODY_REWARDS[default_form]
    pool = tuple((k, s, w, True) for k, s, w in body_entries) + _COMMON_REWARDS
    picker = rng or random
    reward_kind, reward_sn, _, timed = picker.choices(pool, weights=[entry[2] for entry in pool], k=1)[0]
    duration = 2 if timed else 1
    return reward_kind, reward_sn, duration


def package_rewards(sn):
    """Devuelve las prendas ilimitadas (kind, item_sn, duration=4) del paquete indicado."""
    items = FASHION_PACKAGES.get(sn)
    if not items:
        raise ValueError(f"Paquete desconocido: {sn}")
    return [(kind, item_sn, 4) for kind, item_sn in items]


def resolve_pack(kind, sn, entry=None, heart_packs=()):
    """Convierte un paquete comprable/canjeable en (sn_real, cantidad)."""
    if kind != 8:
        return sn, 1
    if sn in PACK_ITEMS:
        return PACK_ITEMS[sn]
    if entry and entry.get("server_sn", sn) != sn and sn not in heart_packs:
        return entry["server_sn"], max(1, int(entry.get("single_quantity") or 1))
    return sn, 1


def xmas_pool(sn):
    """Lista completa de (kind, item_sn, weight, timed) disponible en la caja."""
    form = XMAS_BOX_BODIES.get(sn)
    if form is None:
        return ()
    return tuple((k, s, w, True) for k, s, w in _BODY_REWARDS[form]) + _COMMON_REWARDS


def roll_xmas_box(sn, rng=None):
    """Elige un premio (kind, item_sn, duration) para la X-mas Box indicada."""
    pool = xmas_pool(sn)
    if not pool:
        raise ValueError(f"Caja X-mas desconocida: {sn}")
    picker = rng or random
    reward_kind, reward_sn, _, timed = picker.choices(pool, weights=[entry[2] for entry in pool], k=1)[0]
    if timed:
        durations, d_weights = zip(*DURATION_WEIGHTS)
        duration = picker.choices(durations, weights=d_weights, k=1)[0]
    else:
        duration = 1
    return reward_kind, reward_sn, duration
