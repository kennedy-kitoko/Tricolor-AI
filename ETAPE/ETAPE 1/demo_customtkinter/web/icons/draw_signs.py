from pathlib import Path
from PIL import Image, ImageDraw

output = Path("web/icons")
white, navy, red, amber, ink = "#ffffff", "#125ca5", "#cb2229", "#ffca38", "#202831"

def canvas():
    image = Image.new("RGBA", (128, 128))
    return image, ImageDraw.Draw(image)

def plate(draw, fill):
    draw.rounded_rectangle((6, 6, 122, 122), 16, fill=white, outline=ink, width=2)
    draw.rounded_rectangle((12, 12, 116, 116), 11, fill=fill)

def save(image, name):
    if name in {"bus", "warning"}:
        image.resize((72, 72), Image.Resampling.LANCZOS).save(output / f"{name}.png")

for name in ("car", "truck", "bus", "motorcycle", "person"):
    image, d = canvas()
    plate(d, navy)
    if name == "car":
        d.polygon([(25,66),(39,43),(88,43),(101,66),(101,83),(25,83)], fill=white)
        d.polygon([(40,64),(46,50),(82,50),(89,64)], fill=navy)
        for x in (40,86):
            d.ellipse((x-8,76,x+8,92),fill=white)
    elif name == "truck":
        d.rounded_rectangle((22,37,73,80),5,fill=white)
        d.polygon([(77,52),(94,52),(105,65),(105,80),(77,80)],fill=white)
        d.rectangle((82,58,93,66),fill=navy)
        for x in (42,90):
            d.ellipse((x-9,77,x+9,95),fill=white,outline=navy,width=2)
    elif name == "bus":
        d.rounded_rectangle((31,30,97,93),11,fill=white)
        d.rounded_rectangle((38,40,90,67),4,fill=navy)
        for x in (40,80):
            d.rounded_rectangle((x,84,x+9,99),2,fill=white)
            d.ellipse((x,73,x+8,81),fill=navy)
    elif name == "motorcycle":
        for x in (35,94):
            d.ellipse((x-13,71,x+13,97),outline=white,width=6)
        d.line([(35,84),(52,63),(70,83),(91,83),(83,52),(74,52)],fill=white,width=6,joint="curve")
        d.line([(45,60),(58,60)],fill=white,width=7)
    else:
        d.ellipse((57,26,70,39),fill=white)
        d.line([(63,45),(58,65),(45,85)],fill=white,width=8,joint="curve")
        d.line([(58,64),(72,74),(78,88)],fill=white,width=8,joint="curve")
        d.line([(48,60),(62,46),(75,59),(84,60)],fill=white,width=6,joint="curve")
        for x in (36,55,74,93):
            d.polygon([(x,96),(x+10,96),(x+12,105),(x-2,105)],fill=white)
    save(image, name)

image, d = canvas()
d.polygon([(41,5),(87,5),(123,41),(123,87),(87,123),(41,123),(5,87),(5,41)],fill=white,outline=ink,width=2)
d.polygon([(44,12),(84,12),(116,44),(116,84),(84,116),(44,116),(12,84),(12,44)],fill=red)
letters = [
    [(25,55),(37,55),(37,59),(30,59),(30,62),(37,62),(37,73),(25,73),(25,69),(32,69),(32,66),(25,66)],
    [(42,55),(57,55),(57,60),(52,60),(52,73),(47,73),(47,60),(42,60)],
]
for polygon in letters:
    d.polygon(polygon,fill=white)
d.rounded_rectangle((62,55,78,73),3,fill=white)
d.rectangle((67,60,73,68),fill=red)
d.rectangle((84,55,88,73),fill=white)
d.rounded_rectangle((84,55,101,66),3,fill=white)
d.rectangle((89,59,96,62),fill=red)
save(image,"stop")

image, d = canvas()
d.ellipse((5,5,123,123),fill=white,outline=ink,width=2)
d.ellipse((12,12,116,116),fill=red)
d.rounded_rectangle((28,56,100,72),3,fill=white)
save(image,"wrong_way")

image, d = canvas()
d.polygon([(64,7),(124,111),(117,121),(11,121),(4,111)],fill=white,outline=ink,width=2)
d.polygon([(64,17),(116,111),(12,111)],fill=ink)
d.polygon([(64,27),(106,105),(22,105)],fill=amber)
d.polygon([(58,52),(70,52),(67,82),(61,82)],fill=ink)
d.ellipse((59,88,69,98),fill=ink)
save(image,"warning")
