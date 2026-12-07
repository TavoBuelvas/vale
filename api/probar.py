"""Pruebas rápidas del corazón de Vale desde Cloud Shell.

Uso:
  python probar.py "salí a cine con mi novia y gasté 200 mil"
  python probar.py nota_de_voz.mp3
  python probar.py --frases frases_prueba.csv
"""
import csv
import json
import mimetypes
import sys
import time

from vale_ia import interpretar

MIME = {".wav": "audio/wav", ".mp3": "audio/mp3", ".ogg": "audio/ogg", ".flac": "audio/flac",
        ".aac": "audio/aac", ".m4a": "audio/mp4", ".webm": "audio/webm", ".opus": "audio/ogg", ".mp4": "audio/mp4"}


def mostrar(mov, segundos):
    print(json.dumps(mov.model_dump(), ensure_ascii=False, indent=2))
    print(f"⏱  {segundos:.2f} s")


def probar_frases(ruta):
    filas = list(csv.DictReader(open(ruta, encoding="utf-8")))
    ok_valor = ok_cat = ok_nat = 0
    tiempos = []
    for f in filas:
        t0 = time.time()
        mov = interpretar(texto=f["frase"])
        tiempos.append(time.time() - t0)
        v = mov.valor == int(f["valor"])
        c = mov.categoria == f["categoria"]
        n = mov.naturaleza == f["naturaleza"]
        ok_valor += v; ok_cat += c; ok_nat += n
        marca = "✅" if v and c else "❌"
        print(f"{marca} {f['frase'][:45]:<45} -> {mov.valor:>9} {mov.categoria:<15} {mov.naturaleza}"
              + ("" if v and c else f"   (esperado: {f['valor']} {f['categoria']})"))
        time.sleep(0.5)  # no saturar la cuota
    total = len(filas)
    print(f"\nValor correcto:      {ok_valor}/{total} = {ok_valor/total:.0%}")
    print(f"Categoría correcta:  {ok_cat}/{total} = {ok_cat/total:.0%}")
    print(f"Naturaleza correcta: {ok_nat}/{total} = {ok_nat/total:.0%}")
    print(f"Tiempo promedio: {sum(tiempos)/total:.2f} s · máximo: {max(tiempos):.2f} s")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    if sys.argv[1] == "--frases":
        probar_frases(sys.argv[2])
    elif any(sys.argv[1].lower().endswith(ext) for ext in MIME):
        ruta = sys.argv[1]
        mime = MIME["." + ruta.rsplit(".", 1)[-1].lower()]
        t0 = time.time()
        mov = interpretar(audio=open(ruta, "rb").read(), mime_type=mime)
        mostrar(mov, time.time() - t0)
    else:
        t0 = time.time()
        mov = interpretar(texto=" ".join(sys.argv[1:]))
        mostrar(mov, time.time() - t0)
