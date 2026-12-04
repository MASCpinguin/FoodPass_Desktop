-- =============================================================================
-- FoodPass Escritorio — Datos iniciales (solo datos, sin cambios de esquema)
-- Base: foodpass_db2.3 · Contrato de integración v3.0 · 2 dic 2026
-- =============================================================================

-- Que las tildes lleguen bien sin importar cómo se ejecute el script.
SET NAMES utf8mb4;

-- 1. Cuenta del operador de la cafetería con rol admin.
--    El hash corresponde a la contraseña del seeder de prueba, que es conocida:
--    después de cargar este script, cámbiala con el paso 3 (al final).
--    La contraseña nueva la entrega el soporte técnico por un medio privado.
INSERT INTO `usuarios` (`nombre`, `email`, `password_hash`, `documento`, `activo`)
VALUES ('Operador Cafetería', 'operador.cafeteria@foodpass.com',
        '$2b$10$CuWH.8ggbSn4nI34F5NZPOUGOqbhxQHWCaQOrjxaXWBEVM.vlLi5a', NULL, 1);

INSERT INTO `rol_usuario` (`usuario_id`, `rol_id`)
SELECT u.id, r.id FROM `usuarios` u JOIN `roles` r ON r.nombre = 'admin'
 WHERE u.email = 'operador.cafeteria@foodpass.com';

-- 2. Lista de beneficiarios del entorno simulado (sandbox, sin ODS):
--    copia a beneficiarios_sena los beneficiarios de prueba que ya tienen cuenta en usuarios.
INSERT INTO `beneficiarios_sena` (`numero_documento`, `nombre_completo`, `email`, `activo`, `sincronizado_at`)
SELECT u.documento, u.nombre, u.email, u.activo, NOW()
  FROM `usuarios` u
  JOIN `rol_usuario` ru ON ru.usuario_id = u.id
  JOIN `roles` r ON r.id = ru.rol_id AND r.nombre = 'beneficiario'
 WHERE NOT EXISTS (SELECT 1 FROM `beneficiarios_sena` b WHERE b.email = u.email);

-- 2.1 Beneficiario sin cuenta en FoodPass (prueba del mensaje SIN_CUENTA)
INSERT INTO `beneficiarios_sena` (`numero_documento`, `nombre_completo`, `email`, `activo`, `sincronizado_at`)
VALUES ('1040009999', 'Aprendiz Sin Cuenta', 'sin.cuenta.demo@soy.sena.edu.co', 1, NOW());

-- 2.2 Beneficiario inactivo (prueba del mensaje BENEFICIARIO_INACTIVO)
UPDATE `beneficiarios_sena` SET `activo` = 0 WHERE `numero_documento` = '1040002900';

-- 3. Cambiar la contraseña del operador (obligatorio; contrato v3.0, sección 9).
--    a) Genera el hash bcrypt de la contraseña nueva desde la carpeta de la API:
--         node -e "console.log(require('bcryptjs').hashSync(process.argv[1], 10))" "CONTRASEÑA_NUEVA"
--       (si la API usa el paquete bcrypt en lugar de bcryptjs, cambia el nombre en require).
--    b) Pega el hash y ejecuta:
-- UPDATE `usuarios` SET `password_hash` = '<HASH_NUEVO>'
--  WHERE `email` = 'operador.cafeteria@foodpass.com';

-- Reversión:
-- DELETE FROM beneficiarios_sena;   -- solo si estaba vacía antes de este script
-- DELETE ru FROM rol_usuario ru JOIN usuarios u ON u.id = ru.usuario_id
--  WHERE u.email = 'operador.cafeteria@foodpass.com';
-- DELETE FROM usuarios WHERE email = 'operador.cafeteria@foodpass.com';
