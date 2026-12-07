# Resultados de la prueba de precisión

Prueba ejecutada el 30 de noviembre de 2026 en Cloud Shell, modelo `gemini-3.8-flash` (Vertex AI, ubicación `global`), temperatura 0.

```bash
cd api && python3 probar.py --frases ../pruebas/frases_prueba.csv
```

| Medida | Resultado |
| :--- | :--- |
| Valor correcto | 20/20 = 100 % |
| Categoría correcta | 20/20 = 100 % |
| Naturaleza correcta | 19/20 = 95 % |
| Tiempo promedio | 3,53 s |
| Tiempo máximo | 8,14 s |

**Única falla:** "almorcé en el corrientazo 15 mil" se clasificó como *gusto* (se esperaba *necesidad*). Se agregó a las instrucciones que el almuerzo diario sencillo es una necesidad; la frase pasó en la prueba siguiente.

**Casos adicionales verificados:** nota de voz real (`.mp4`) transcrita y clasificada; "40 lucas en pola con los parceros" → 40.000, entretenimiento, gusto; "me llegó la prima, un palo 500" → ingreso de 1.500.000; "hola Vale, ¿cómo estás?" → no entendido, con una pregunta para la persona.
