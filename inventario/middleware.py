from django.shortcuts import redirect, render
from django.urls import reverse


class LoginRequeridoMiddleware:
    """
    1. Exige login para cualquier página que no sea pública.
    2. Superusuarios y el grupo Administrador ven todo.
    3. Todos los demás SOLO ven las rutas de su rol (negar por defecto).
       Un usuario sin rol no ve nada.
    4. El rol Cliente solo ve /mi-credito/ (su propia cuenta).
    5. Al entrar a "/" cada rol llega a su propia página de inicio.
    """

    RUTAS_PUBLICAS = [
        '/login/',
        '/logout/',
        '/admin/',
        '/static/',
        '/media/',
    ]
    
    RUTAS_AUTENTICADAS = [
        '/novedades/',
    ]

    RUTAS_PERMITIDAS_POR_ROL = {
        'Bodega': [
            '/inventarioMovimiento/salida/',
            '/producto/producto_lista/',
            '/producto/producto_detalle/',
            '/productos/buscar_ajax/',
        ],
        'Mostrador': [
            '/producto/producto_lista/',
            '/producto/producto_detalle/',
            '/productos/exportar/',
            '/inventarioMovimiento/salida/',
            '/inventarioMovimiento/historial/',
            '/productos/buscar_ajax/',
            '/dashboard/dashboard/',
            '/credito/cliente_lista/',
            '/credito/cliente_detalle/',
            '/credito/clientes/',
            '/credito/movimiento/',
            '/credito/cliente/',
            

        ],
        'Oficina': [
            '/dashboard/dashboard/',
            '/producto/producto_lista/',
            '/producto/producto_detalle/',
            '/producto/producto_crear/',
            '/producto/producto_editar/',
            '/producto/historial_precios/',
            '/eliminarProducto/',
            '/productos/buscar_ajax/',
            '/inventarioMovimiento/salida/',
            '/inventarioMovimiento/entrada/',
            '/inventarioMovimiento/historial/',
            '/proveedorEmpresa/proveedorEmpresa_lista/',
            '/proveedorEmpresa/proveedorEmpresa_detalle/',
            '/proveedorEmpresa/proveedorEmpresa_editar/',
            '/eliminarProveedor/',
            '/contactoProveedor/contactoProveedor_lista/',
            '/contactoProveedor/contactoProveedor_detalle/',
            '/contactoProveedor/contactoProveedor_crear/',
            '/contactoProveedor/contactoProveedor_editar/',
            '/contacto_proveedor/',
            '/categoriaProducto/categoria_lista/',
            '/categoriaProducto/categoria_detalle/',
            '/categoriaProducto/categoria_crear/',
            '/categoriaProducto/categoria_editar/',
            '/categoriaProducto/',
        ],
        'Cliente': [
            '/mi-credito/',
        ],
    }

    # Página de inicio de cada rol (a donde llega después de iniciar sesión)
    INICIO_POR_ROL = {
        'Mostrador': '/dashboard/dashboard/',
        'Oficina': '/dashboard/dashboard/',
        'Bodega': '/producto/producto_lista/',
        'Cliente': '/mi-credito/',
    }

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def _es_cliente_con_cuenta(request, grupos_usuario):
        """Solo cuenta como cliente si además tiene una cuenta de crédito ligada."""
        return 'Cliente' in grupos_usuario and getattr(request.user, 'cliente_credito', None) is not None

    def _inicio_del_usuario(self, request, grupos_usuario):
        """Primera página permitida para el usuario según sus roles (los de trabajo primero)."""
        for rol in ('Mostrador', 'Oficina', 'Bodega'):
            if rol in grupos_usuario:
                return self.INICIO_POR_ROL[rol]
        if 'Cliente' in grupos_usuario:
            # Si no tiene cuenta ligada, /mi-credito/ le muestra un aviso claro
            return self.INICIO_POR_ROL['Cliente']
        return None

    def __call__(self, request):
        ruta_es_publica = any(request.path.startswith(r) for r in self.RUTAS_PUBLICAS)
        
        # 1. Sin sesión y ruta no pública -> manda a login
        if not request.user.is_authenticated and not ruta_es_publica:
            return redirect(f"{reverse('login')}?next={request.path}")
        
        # 2. Con sesión: solo pasa lo que está permitido explícitamente
        if request.user.is_authenticated and not ruta_es_publica:
            grupos_usuario = set(request.user.groups.values_list('name', flat=True))

            # 2a. Acceso total: superusuario o grupo Administrador
            if request.user.is_superuser or 'Administrador' in grupos_usuario:
                return self.get_response(request)

            if any(request.path.startswith(r) for r in self.RUTAS_AUTENTICADAS):
                return self.get_response(request)

            # 2b. La página de inicio "/" es solo de administradores:
            #     a los demás se les manda a la página de inicio de su rol.
            if request.path == '/':
                inicio = self._inicio_del_usuario(request, grupos_usuario)
                if inicio:
                    return redirect(inicio)

            # 2c. Todos los demás: solo las rutas de SUS roles
            permitido = False
            for rol in grupos_usuario:
                rutas_del_rol = self.RUTAS_PERMITIDAS_POR_ROL.get(rol, [])
                if any(request.path.startswith(r) for r in rutas_del_rol):
                    permitido = True
                    break

            if not permitido:
                # Un cliente (con cuenta) que intenta salir de su portal, regresa a él.
                # Si solo tiene un rol de trabajo, ve la página de "sin permiso".
                if self._es_cliente_con_cuenta(request, grupos_usuario) and not (
                    grupos_usuario & {'Mostrador', 'Oficina', 'Bodega'}
                ):
                    return redirect('/mi-credito/')
                return render(request, 'errors/sin_permiso.html', status=403)
        return self.get_response(request)