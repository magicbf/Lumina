"""Image extensions shared by the viewer and Windows setup."""

QT_SUFFIXES = frozenset("""
    .png .apng .jpg .jpeg .jpe .jfif .webp .gif .bmp .dib .tif .tiff
    .ico .cur .svg .svgz .tga .icns .pbm .pgm .ppm .pnm .xbm .xpm
""".split())

PILLOW_SUFFIXES = frozenset("""
    .avif .avifs .heic .heif .hif .jxl .jp2 .j2k .jpc .jpf .jpx .j2c
    .qoi .psd .pcx .dcx .dds .mpo .blp .fits .fit .fli .flc .ftc .ftu
    .gbr .im .msp .pcd .pfm .pxr .bw .rgb .rgba .sgi .ras .icb .vda .vst
    .wmf .emf
""".split())

RAW_SUFFIXES = frozenset("""
    .3fr .arw .cr2 .cr3 .crw .dcr .dng .erf .fff .iiq .kdc .mef .mos
    .mrw .nef .nrw .orf .pef .raf .raw .rw2 .rwl .sr2 .srf .srw .x3f
""".split())

ASSOC_EXTS = tuple(sorted(QT_SUFFIXES | PILLOW_SUFFIXES | RAW_SUFFIXES))
