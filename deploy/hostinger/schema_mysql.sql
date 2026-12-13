-- =============================================================================
-- PeyPoints / Lealtad CoDi — Esquema Relacional MySQL / MariaDB (Hostinger)
-- Nota: El contenedor ejecuta automáticamente SQLModel.metadata.create_all() y
-- seed.py al arrancar, pero este archivo sirve como referencia o importación
-- directa en phpMyAdmin si se desea inspeccionar la estructura manualmente.
-- =============================================================================

SET NAMES utf8mb4;
SET time_zone = '+00:00';

CREATE TABLE IF NOT EXISTS `negocios_config` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `nombre_negocio` VARCHAR(120) NOT NULL,
  `modo_lealtad` VARCHAR(30) NOT NULL DEFAULT 'VISITS',
  `regla_json` JSON NOT NULL,
  `activo` TINYINT(1) NOT NULL DEFAULT 1,
  `horario` VARCHAR(120) DEFAULT NULL,
  `descripcion` VARCHAR(255) DEFAULT NULL,
  `ubicacion` VARCHAR(255) DEFAULT NULL,
  `redes` VARCHAR(255) DEFAULT NULL,
  `logo_url` VARCHAR(255) DEFAULT NULL,
  `periodo_bloqueo_dias` INT NOT NULL DEFAULT 30,
  `ultimo_cambio_programa_en` DATETIME DEFAULT NULL,
  `bloqueado_hasta` DATETIME DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `usuarios` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `username` VARCHAR(60) NOT NULL,
  `nombre` VARCHAR(100) NOT NULL,
  `password_hash` VARCHAR(255) NOT NULL,
  `rol` VARCHAR(20) NOT NULL DEFAULT 'CLIENTE',
  `negocio_id` INT NOT NULL DEFAULT 1,
  `telefono` VARCHAR(10) DEFAULT NULL,
  `activo` TINYINT(1) NOT NULL DEFAULT 1,
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `ix_usuarios_username` (`username`),
  KEY `ix_usuarios_rol` (`rol`),
  KEY `ix_usuarios_negocio_id` (`negocio_id`),
  KEY `ix_usuarios_telefono` (`telefono`),
  CONSTRAINT `fk_usuarios_negocio` FOREIGN KEY (`negocio_id`) REFERENCES `negocios_config` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `clientes` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `telefono` VARCHAR(10) NOT NULL,
  `nombre` VARCHAR(100) NOT NULL,
  `puntos_saldo` DECIMAL(12,2) NOT NULL DEFAULT 0.00,
  `visitas_acumuladas` INT NOT NULL DEFAULT 0,
  `gasto_acumulado_mxn` DECIMAL(12,2) NOT NULL DEFAULT 0.00,
  `nivel_vip` VARCHAR(20) NOT NULL DEFAULT 'BRONCE',
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `ix_clientes_telefono` (`telefono`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `clientes_negocio_saldos` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `cliente_id` INT NOT NULL,
  `negocio_id` INT NOT NULL,
  `puntos_saldo` DECIMAL(12,2) NOT NULL DEFAULT 0.00,
  `visitas_acumuladas` INT NOT NULL DEFAULT 0,
  `gasto_acumulado_mxn` DECIMAL(12,2) NOT NULL DEFAULT 0.00,
  `nivel_vip` VARCHAR(20) NOT NULL DEFAULT 'BRONCE',
  `actualizado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_cliente_negocio_saldo` (`cliente_id`, `negocio_id`),
  KEY `ix_cns_cliente_id` (`cliente_id`),
  KEY `ix_cns_negocio_id` (`negocio_id`),
  CONSTRAINT `fk_cns_cliente` FOREIGN KEY (`cliente_id`) REFERENCES `clientes` (`id`),
  CONSTRAINT `fk_cns_negocio` FOREIGN KEY (`negocio_id`) REFERENCES `negocios_config` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `productos_servicios` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `codigo` VARCHAR(64) NOT NULL,
  `negocio_id` INT NOT NULL DEFAULT 1,
  `nombre` VARCHAR(120) NOT NULL,
  `precio_mxn` DECIMAL(12,2) NOT NULL,
  `descripcion` VARCHAR(255) NOT NULL,
  `tipo` VARCHAR(20) NOT NULL DEFAULT 'PRODUCTO',
  `activo` TINYINT(1) NOT NULL DEFAULT 1,
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `ix_productos_servicios_codigo` (`codigo`),
  KEY `ix_productos_servicios_negocio_id` (`negocio_id`),
  CONSTRAINT `fk_productos_negocio` FOREIGN KEY (`negocio_id`) REFERENCES `negocios_config` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `ordenes` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `num_ref` VARCHAR(64) NOT NULL,
  `negocio_id` INT NOT NULL,
  `cliente_id` INT NOT NULL,
  `monto_mxn` DECIMAL(12,2) NOT NULL,
  `canal` VARCHAR(10) NOT NULL,
  `concepto` VARCHAR(40) DEFAULT NULL,
  `estado` VARCHAR(32) NOT NULL DEFAULT 'PENDING',
  `pey_transaction_id` VARCHAR(128) DEFAULT NULL,
  `qr_data` TEXT DEFAULT NULL,
  `date_paid` DATETIME DEFAULT NULL,
  `expira_en` DATETIME DEFAULT NULL,
  `confirmacion_token` VARCHAR(128) DEFAULT NULL,
  `confirmacion_expira_en` DATETIME DEFAULT NULL,
  `doble_cobro_detectado` TINYINT(1) NOT NULL DEFAULT 0,
  `transacciones_previas` JSON DEFAULT NULL,
  `notification_sent` TINYINT(1) NOT NULL DEFAULT 0,
  `raw_webhook_payload` TEXT DEFAULT NULL,
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `ix_ordenes_num_ref` (`num_ref`),
  UNIQUE KEY `ix_ordenes_pey_transaction_id` (`pey_transaction_id`),
  KEY `ix_ordenes_negocio_id` (`negocio_id`),
  KEY `ix_ordenes_cliente_id` (`cliente_id`),
  KEY `ix_ordenes_estado` (`estado`),
  CONSTRAINT `fk_ordenes_negocio` FOREIGN KEY (`negocio_id`) REFERENCES `negocios_config` (`id`),
  CONSTRAINT `fk_ordenes_cliente` FOREIGN KEY (`cliente_id`) REFERENCES `clientes` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `ledger_puntos` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `cliente_id` INT NOT NULL,
  `orden_id` INT NOT NULL,
  `pey_transaction_id` VARCHAR(128) NOT NULL,
  `modo_aplicado` VARCHAR(30) NOT NULL,
  `beneficio_otorgado` VARCHAR(255) NOT NULL,
  `ahorro_comision_mxn` DECIMAL(12,4) NOT NULL,
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `ix_ledger_puntos_orden_id` (`orden_id`),
  UNIQUE KEY `ix_ledger_puntos_pey_transaction_id` (`pey_transaction_id`),
  KEY `ix_ledger_puntos_cliente_id` (`cliente_id`),
  CONSTRAINT `fk_ledger_cliente` FOREIGN KEY (`cliente_id`) REFERENCES `clientes` (`id`),
  CONSTRAINT `fk_ledger_orden` FOREIGN KEY (`orden_id`) REFERENCES `ordenes` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `empresas_afiliadas` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `nombre` VARCHAR(120) NOT NULL,
  `giro` VARCHAR(80) DEFAULT NULL,
  `descripcion` VARCHAR(255) NOT NULL,
  `contacto` VARCHAR(120) DEFAULT NULL,
  `ubicacion` VARCHAR(255) DEFAULT NULL,
  `logo_url` VARCHAR(255) DEFAULT NULL,
  `activa` TINYINT(1) NOT NULL DEFAULT 1,
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `ix_empresas_afiliadas_nombre` (`nombre`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `recompensas_afiliadas` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `empresa_id` INT NOT NULL,
  `titulo` VARCHAR(120) NOT NULL,
  `descripcion` VARCHAR(255) NOT NULL,
  `nivel_minimo` VARCHAR(20) NOT NULL DEFAULT 'BRONCE',
  `puntos_costo` DECIMAL(12,2) NOT NULL DEFAULT 0.00,
  `activa` TINYINT(1) NOT NULL DEFAULT 1,
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_recompensas_afiliadas_empresa_id` (`empresa_id`),
  CONSTRAINT `fk_recompensas_afiliadas_empresa` FOREIGN KEY (`empresa_id`) REFERENCES `empresas_afiliadas` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `recompensas_canjeadas` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `cliente_id` INT NOT NULL,
  `negocio_id` INT DEFAULT 1,
  `empresa_afiliada_id` INT DEFAULT NULL,
  `codigo_cupon` VARCHAR(32) NOT NULL,
  `descripcion` VARCHAR(255) NOT NULL,
  `canjeado` TINYINT(1) NOT NULL DEFAULT 0,
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `ix_recompensas_canjeadas_codigo_cupon` (`codigo_cupon`),
  KEY `ix_recompensas_canjeadas_cliente_id` (`cliente_id`),
  CONSTRAINT `fk_recompensas_cliente` FOREIGN KEY (`cliente_id`) REFERENCES `clientes` (`id`),
  CONSTRAINT `fk_recompensas_negocio` FOREIGN KEY (`negocio_id`) REFERENCES `negocios_config` (`id`),
  CONSTRAINT `fk_recompensas_empresa_afiliada` FOREIGN KEY (`empresa_afiliada_id`) REFERENCES `empresas_afiliadas` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
