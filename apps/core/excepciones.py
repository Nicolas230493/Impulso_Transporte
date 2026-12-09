class ErrorNegocio(Exception):
    """Violación de una regla de negocio. Se muestra al usuario tal cual."""

    codigo = "REGLA_NEGOCIO"
    status = 400

    def __init__(self, mensaje: str, codigo: str | None = None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        if codigo:
            self.codigo = codigo


class EstadoInvalido(ErrorNegocio):
    codigo = "ESTADO_INVALIDO"
    status = 409


class ConflictoConcurrencia(ErrorNegocio):
    codigo = "CONFLICTO_VERSION"
    status = 409

    def __init__(self, mensaje: str = "El trámite fue modificado por otro usuario, recargá la página."):
        super().__init__(mensaje)
