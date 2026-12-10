# Amigo secreto (Manito): premio del nivel 5 (CUIContentManitRewardSelectItem)
Análisis estático de `client\LoveRitmo.exe` y de las tablas PARAM de `local-media\ee68b600…\PARAM`.
**R** = leído (dirección o fichero). **I** = inferido.
Implementado en `servidor/juego/manito.py` (reward_sn) y `servidor/main.py` (manito_prize, por correo).

## 1. Tabla detrás del popup: `Manito_Reward.slk` (sí se descifra)
* Gestor `[0xd5c7cc]` creado en 0x7fb3c4 → ctor **0x8407c2**, que carga `Manito_Reward.slk` (cadena 0xb6dab0, push en 0x840810) con 5 columnas:
  col 1 entero, cols 2–5 **cadenas** (tipos 1,7,7,7,7 en la llamada 0x9ba3f0, R 0x84081a–0x840838).
  Registro de 0x7c B (R 0x8408c7–0x840906): +8 `Slot_Seq`, +0xc `Male_ItemType`, +0x28 `Male_ItemSN`, +0x44 `Female_ItemType`, +0x60 `Female_ItemSN`. Mapa por `Slot_Seq` en +0x18; búsqueda 0x8301a1 (R).
  *Corrección al spec anterior:* 0x8407c2 no es el gestor NewCouple; el popup **no** usa NewCoupleItemInfoTable (R).
* Contenido (R, `manito_reward.slk`): Slot_Seq 1..10 → `Male_ItemType = Female_ItemType = "AccItemImage"`, `Male_ItemSN = Female_ItemSN = "FootHold<n>"`.
  Pese al nombre, la columna "ItemSN" es un **nombre de fichero de imagen**, no un SN numérico (R: cadena).
* Uso en el popup (bucle i=0..9, id = i+1, R 0x673176–0x6732f4): `rec = 0x8301a1(id)`. Se lee el género `[[[0xd5cae4]+0x18]+0x10]+8`:
  0 → columnas Male, 1 → Female, otro → sin icono (R 0x673215–0x673255). Los valores 0 = Male y 1 = Female coinciden con `avatar_inventory.character_form` (I).
  El icono es `sprintf("MediaPath\UI\%s\", tipo)` (0xb09494) + `sprintf("%s.png", sn)` (0xacf778) → **`MediaPath\UI\AccItemImage\FootHold<n>.png`** (R 0x67322d–0x6732b1).
  Los ficheros `UI\AccItemImage\foothold1..10.png` existen (R).
* El cliente solo dibuja imágenes. **No conoce ningún SN, duración ni cantidad del premio**: envía solo `292 [02, id]` (R). La asignación id → objeto es del servidor.

## 2. Los objetos: accesorios "FootHold" (pisadas) de `ItemTable_Acc.slk`
Cruce por `strFileName == "FootHold<n>"` + `eGender` (I, muy probable: mismo nombre de fichero que el icono del popup y descripción "Recibe este ítem como premio").
Todos tienen (R, `itemtable_acc.txt`): `ePart=FootHold`, `byCondition=SoldOut` (no se venden), `Cash`, `strBuyDate=A|B|C` (día/semana/mes, **sin permanente**), precio 100 y bonus 0.
`ManitoFootHold.slk` (gestor `[0xd5c7d4]`, consultado por SN en 0x59abae para las partículas) lista justo los iSN **1453–1472** (R) → son las pisadas de Manito.

| elección | kind | SN chico (Male) | SN chica (Female) | nombre chico / chica (R) |
|---|---|---|---|---|
| 1 | 7 Acc | 1453 | 1463 | M)Blanco brillante / F)Bling bling blanco |
| 2 | 7 | 1454 | 1464 | M)Azul brillante / F)Bling bling azul |
| 3 | 7 | 1455 | 1465 | M)Amarillo 1 / F)Bling amarillo 1 |
| 4 | 7 | 1456 | 1466 | M)Amarillo y verde / F)Bling amarillo 2 |
| 5 | 7 | 1457 | 1467 | M)Arcoiris 1 / F)Bling arcoiris |
| 6 | 7 | 1458 | 1468 | M)Blanco radiante / F)Blanco radiante |
| 7 | 7 | 1459 | 1469 | M)Azul fosforescente / F)Azul radiante |
| 8 | 7 | 1460 | 1470 | M)Amarillo 2 / F)Amarillo radiante |
| 9 | 7 | 1461 | 1471 | M)Amarillo y azul / F)Amarillo y verde |
| 10 | 7 | 1462 | 1472 | M)Arcoiris 2 / F)Arcoiris radiante |

Fórmula: `SN = 1452 + elección` (chico) y `SN = 1462 + elección` (chica) (R por tabla, I la regla).
* **Género (I):** el popup muestra la columna del género propio, pero ambas apuntan al mismo icono. Las filas Acc tienen `eGender` Male o Female: entregar la del género del personaje (`character_gender`).
* **Duración (I):** no está en ninguna tabla del cliente. `strBuyDate=A|B|C` solo admite duración 1, 2 o 3. Propuesta: **3 (mes)**, o 1..3 si se quiere variar. No usar 4 (permanente): no existe para estos SN.
* **Cantidad:** 1 (I; los Acc no tienen cantidad).
* Riesgo: el correo comprueba "en venta" (correo_y_regalos.md §208) y estos SN están `SoldOut`. La entrega interna del servidor debe saltarse esa comprobación (I).

## 3. Qué hace el cliente tras `293 [02, 01, nivel, actual u16, máximo u16]`
* Callback 0x6722c5, rama sel 2 (R 0x672353–0x6723a1): repinta el medidor con (nivel, actual, máximo) del paquete y abre `UIPopupManitoRewardMsgBox` (ctor 0x67397b, imagen `MediaPath\UI\Diary\Manito\manito_success_popup.png`). Después desactiva el botón. No lee más datos ni espera otro paquete.
* El texto está **dentro de la imagen** (R, `manito_success_popup.png`): «Te enviamos un pequeño presente… ¡Verifica tu bandeja de entrada!».
  → El original entregaba el premio **por correo**, y el popup es el mismo en todos los niveles 1–5 (no hay comprobación de nivel en 0x672353, R).
  Se recomienda (I): correo tipo 3 con adjunto (kind 7, SN, duración) y el aviso 526 en caliente, como en correo_y_regalos.md.
* El popup de elección (`manito_item_popup.png`, R) solo dice «Seleccionar tu premio». No muestra nombres ni duraciones.

## 4. Medidor del nivel 5 / reinicio
* El cliente no tiene lógica de reinicio: muestra el nivel, actual y máximo que mande el 293 (R 0x672358). El botón se activa solo con `actual == máximo` y nivel 1..5 (R 0x6722fa–0x672307). `panel+0x38` no se actualiza en sel 2 (R).
  Si se responde con nivel 5, actual 0 y máximo M, el medidor sale vacío y se puede volver a llenar y elegir otro premio. Si se responde con nivel 6, el botón no se activa nunca (I).
* `ManitoMentoPoint.slk` (R): niveles 1..5, **MaxPoint = 5000** en todos. El cliente lo carga (gestor `[0xd5c7d0]`, ctor 0x8402ed), pero **nunca lo lee** (solo se crea y se libera: 0x7fb3f9, 0x7f9860, R).
  Es el valor original del máximo por nivel (I). El servidor actual usa 30..70.
* Niveles 1–4: el cliente envía elección 0 y no hay tabla de premio para ellos (R: Manito_Reward solo tiene 1..10). Qué daba el original: **desconocido** (I: algo por correo, según el popup).

## 5. Resumen para el servidor
`claim` en nivel 5: `kind=7, SN = (1452 si chico, 1462 si chica) + elección, duración=3, cantidad 1` por correo.
Responder `293 02 01 05 0000 <máx>` (reinicio a 0 en nivel 5, I). Los niveles 1–4 pueden seguir pagando oro, o mandar otro objeto por correo, porque el popup dice «revisa tu bandeja» (I).
