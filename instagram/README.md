# Publicador de Instagram

- `cola/`: una ficha `.json` por publicación. Solo sale si lleva `"aprobado": true` y ha llegado su hora.
- `media/`: las imágenes (JPG) y los vídeos (MP4). Son públicos desde que se suben.
- `publicado.json`: lo que ya ha salido. No se repite nada que esté aquí.
- La clave de Meta va en el secreto `INSTAGRAM_TOKEN` del repositorio. Nunca en un archivo.

```json
{"tipo": "carrusel", "cuando": "2027-01-05T19:00:00+01:00", "aprobado": true,
 "pie": "Texto #hashtag", "archivos": ["pliometria-1.jpg", "pliometria-2.jpg"]}
```

`tipo`: `carrusel` (2 a 10 imágenes), `foto` o `reel` (un MP4 y, si se quiere, `"portada": "x.jpg"`).
Para pararlo todo: pestaña Actions → Instagram → Disable workflow.
