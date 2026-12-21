# app/core/constants.py
# Constantes compartilhadas pelos casos de uso de upload (perfil, criação de cosméticos, posts e
# comentários). Os limites equivalentes do frontend ficam em constants/uploads.ts,
# constants/validation.ts e constants/posts.ts do Next.js.

# Bytes em um megabyte
MB = 1024 * 1024

# Formatos de imagem aceitos nos uploads
ALLOWED_IMAGE_EXTENSIONS = {'jpg', 'jpeg', 'png', 'gif', 'jfif'}
ALLOWED_IMAGE_MIME_TYPES = {'image/jpeg', 'image/png', 'image/gif', 'image/jfif'}

# Tipo de conteúdo das imagens salvas no R2 (todas convertidas para WebP)
WEBP_MIME_TYPE = 'image/webp'

# Formatos de vídeo aceitos nos posts e comentários (todos convertidos para MP4)
ALLOWED_VIDEO_EXTENSIONS = {'mp4', 'webm', 'mov'}
ALLOWED_VIDEO_MIME_TYPES = {'video/mp4', 'video/webm', 'video/quicktime'}

# Tipo de conteúdo dos vídeos salvos no R2
MP4_MIME_TYPE = 'video/mp4'

# Texto de posts e comentários (caracteres)
MAX_POST_CONTENT_LENGTH = 2000
MAX_COMMENT_CONTENT_LENGTH = 1000

# Quantidade de mídias por post e por comentário/resposta
MAX_MEDIA_PER_POST = 10
MAX_MEDIA_PER_COMMENT = 4

# Lado maior (px) das mídias de post/comentário salvas: imagens e vídeos são reduzidos até este
# valor, mantendo a proporção e sem ampliar
MEDIA_MAX_SIDE = 1280

# Tamanho máximo de cada mídia de post/comentário e duração máxima de vídeo
MAX_POST_IMAGE_SIZE = 10 * MB
MAX_POST_GIF_SIZE = 8 * MB
MAX_POST_VIDEO_SIZE = 100 * MB
MAX_VIDEO_DURATION_SECONDS = 180
