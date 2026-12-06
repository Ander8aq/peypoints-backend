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
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `clientes` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `telefono` VARCHAR(10) NOT NULL,
  `nombre` VARCHAR(100) NOT NULL,
  `puntos_saldo` DOUBLE NOT NULL DEFAULT 0,
  `visitas_acumuladas` INT NOT NULL DEFAULT 0,
  `gasto_acumulado_mxn` DOUBLE NOT NULL DEFAULT 0,
  `nivel_vip` VARCHAR(20) NOT NULL DEFAULT 'BRONCE',
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `ix_clientes_telefono` (`telefono`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `ordenes` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `num_ref` VARCHAR(64) NOT NULL,
  `negocio_id` INT NOT NULL,
  `cliente_id` INT NOT NULL,
  `monto_mxn` DOUBLE NOT NULL,
  `canal` VARCHAR(10) NOT NULL,
  `estado` VARCHAR(20) NOT NULL DEFAULT 'PENDING',
  `pey_transaction_id` VARCHAR(128) DEFAULT NULL,
  `date_paid` DATETIME DEFAULT NULL,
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
  `ahorro_comision_mxn` DOUBLE NOT NULL,
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `ix_ledger_puntos_pey_transaction_id` (`pey_transaction_id`),
  KEY `ix_ledger_puntos_cliente_id` (`cliente_id`),
  KEY `ix_ledger_puntos_orden_id` (`orden_id`),
  CONSTRAINT `fk_ledger_cliente` FOREIGN KEY (`cliente_id`) REFERENCES `clientes` (`id`),
  CONSTRAINT `fk_ledger_orden` FOREIGN KEY (`orden_id`) REFERENCES `ordenes` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `recompensas_canjeadas` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `cliente_id` INT NOT NULL,
  `codigo_cupon` VARCHAR(32) NOT NULL,
  `descripcion` VARCHAR(255) NOT NULL,
  `canjeado` TINYINT(1) NOT NULL DEFAULT 0,
  `creado_en` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `ix_recompensas_canjeadas_codigo_cupon` (`codigo_cupon`),
  KEY `ix_recompensas_canjeadas_cliente_id` (`cliente_id`),
  CONSTRAINT `fk_recompensas_cliente` FOREIGN KEY (`cliente_id`) REFERENCES `clientes` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
