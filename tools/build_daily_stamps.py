"""Render the second album sheet on the original perforated stamp stock."""

from pathlib import Path

from PySide6.QtGui import QColor, QImage, QPainter

STAMPS = Path(__file__).resolve().parents[1] / "assets" / "achievements"
# Each character is a 2 x 2 pixel tile. Dots leave the printed ground visible.
ART = {
    "new_line": ("old_friend", [
        "........iiiiiiiiiiii........",
        "........ippppppppppi........",
        "........ipsssssppppi........",
        "........ipsssppppppi........",
        ".....iiiiiiiiiiiiiiiiii.....",
        "...iimmmaaaaaaaaaaaammii....",
        "...iimiiiiiiiiiiiiiiimii....",
        "....iaaaaammmmmmmaaaaai.....",
        "...iaaapipipipipipipaaai....",
        "..iaaapipipipipipipiaaaai...",
        "..iaaaaipppppppppiaaaaaai...",
        "..imaaaaaaaaaaaaaaaaaaami...",
        "...immmmmmmmmmmmmmmmmmmi....",
        "....iiiiiiiiiiiiiiiiiii.....",
    ]),
    "corner_shop": ("thirty_days", [
        "....iiiiiiiiiiiiiiiiiii.....",
        "...issspppssspppssspppsi....",
        "..isssppppsssppppssspppsi...",
        "..isssppppsssppppssspppsi...",
        "...immippimmippimmippimi....",
        "...im................imi....",
        "...im.....iiiiiiii...imi....",
        "...im.....iaaaaaai...imi....",
        "...im.....iaiiiaai...imi....",
        "...im....immmmmmmmi..imi....",
        "...im...ipipipipipmi.imi....",
        "..ipppppppppppppppppppppi...",
        "...isssssssssssssssssssi....",
        "...immmiimmmmmmmmmiimmmi....",
    ]),
    "neighbors": ("echoes", [
        "....iiiiiiii......iiiiiiii..",
        "...impppmppmi....impppmppmi.",
        "...imspsmppmi....impppmspmi.",
        "...imspsmppmi....impppmspmi.",
        "...immmmmmmmi....immmmmmmmi.",
        "...impppmppmi....impppmppmi.",
        "...impppmppmi....impppmppmi.",
        "..iimmmmmmmmii..iimmmmmmmmii",
        ".....ii............ii.......",
        ".......ii........ii.........",
        "........aiiiiiiiip..........",
        "........aaa...sssp..........",
        "........aaa...sssp..........",
        "........ma....mms...........",
    ]),
    "seven_colors": ("alphabet", [
        "..........iiiiiiii..........",
        ".......iii111ii222iii.......",
        "......i111111ii222222i......",
        ".....i1111111ii2222222i.....",
        "....i333ii111ii222ii444i....",
        "....i33333iiiiiiii44444i....",
        "....i33333ii5555ii44444i....",
        "....i3333ii555555ii4444i....",
        "....i333ii55555555ii444i....",
        "....i33ii5555555555ii44i....",
        "....iiiiiiiiiiiiiiiiiiii....",
        "....i66666666ii77777777i....",
        "....i66666666ii77777777i....",
        "...immmmmmmmmmmmmmmmmmmmi...",
    ]),
    "postmarks": ("four_letters", [
        ".................iiii.......",
        "...............iiaaaaii.....",
        "...iiiiiiiiiiiiaaaiiaaai....",
        "..ipppppppppppiapappapaaai..",
        "..ipmmmmmmmmppiaapaapaaai...",
        "..ippppppppppppiaaaaaaai....",
        "..ipmmmmmmppppiissiiiipppi..",
        "..ippppppppppissssssippppi..",
        "..ipmmmmppppissppsppsipppi..",
        "..ipppppppppispppsppsipppi..",
        "..ipmmmmpppppissppssippppi..",
        "..ipppppppppppiissiipppppi..",
        "..immmmmmmmmmmmmmmmmmmmmmi..",
        "...iiiiiiiiiiiiiiiiiiiiii...",
    ]),
    "four_seasons": ("first_press", [
        "...iiiiiiiiiiiiiiiiiiiiii...",
        "...iaaaiaaaa555i55pp5555i...",
        "...iaaaia6aa555i555pp555i...",
        "...ia66666aa555i55555555i...",
        "...iaa6i6aaa555i55555555i...",
        "...immmmmmmmmmmmmmmmmmmmi...",
        "...i333i3333444i4pp444p4i...",
        "...i33777333444ip444p444i...",
        "...i377i7733444i44p44444i...",
        "...iiiiiiiiiiiiiiiiiiiiii...",
        "..........issssssi..........",
        "..........immmmmmi..........",
        "..........im.....ippppi.....",
        "..........immmmmmmmmmmi.....",
        "..........im........imi.....",
        "..........ii.........ii.....",
    ]),
}
GLASS = ("#E7A2AE", "#EABC8A", "#E4CD92", "#B9CBE6", "#8CBCC6", "#96C7A7", "#B49AC8")
LOCKED_GLASS = ("#9990A6", "#82778E", "#ACA1B4", "#8D839A", "#A398AC", "#B1A5B9", "#93889F")
ACCENTS = {
    "new_line": ("#97D8BD", "#CB8496"), "corner_shop": ("#9DD4AE", "#D7858C"),
    "neighbors": ("#81AEAD", "#DB8E97"), "seven_colors": ("#ACC9DA", "#E6AEBC"),
    "postmarks": ("#5F9791", "#BF7186"), "four_seasons": ("#9CCABC", "#C68C74"),
}


def render(badge: str, stock: str, rows: list[str], earned: bool) -> QImage:
    state = "earned" if earned else "locked"
    image = QImage(str(STAMPS / f"{stock}-{state}.png"))
    if image.isNull():
        raise FileNotFoundError(stock)
    ground = image.pixelColor(10, 11)
    colors = {"i": image.pixelColor(7, 7), "p": image.pixelColor(15, 5),
              "m": image.pixelColor(15, 9)}
    colors["a"], colors["s"] = map(QColor, ACCENTS[badge] if earned else ("#9990A6", "#B1A5B9"))
    colors.update({str(i): QColor(c) for i, c in enumerate(GLASS if earned else LOCKED_GLASS, 1)})
    painter = QPainter(image)
    painter.fillRect(10, 10, 55, 29, ground)
    painter.fillRect(9, 39, 56, 4, ground.darker(115))
    for x in range(11, 63, 4):
        painter.fillRect(x, 41, 2, 1, colors["m"])
    for y, row in enumerate(rows):
        for x, value in enumerate(row):
            if value != ".":
                painter.fillRect(9 + 2*x, 10 + 2*y, 2, 2, colors[value])
    painter.end()
    return image


if __name__ == "__main__":
    for badge, (stock, rows) in ART.items():
        for earned, state in ((True, "earned"), (False, "locked")):
            path = STAMPS / f"{badge}-{state}.png"
            if not render(badge, stock, rows, earned).save(str(path)):
                raise OSError(path)
