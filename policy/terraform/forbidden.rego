package terraform.forbidden

import rego.v1

# Sabit aylik maliyet getiren, projenin kapsami disinda kalan kaynak tipleri (varsayilan liste).
default_forbidden := {
	"aws_nat_gateway",
	"aws_lb",
	"aws_alb",
	"aws_db_instance",
	"aws_rds_cluster",
	"aws_eks_cluster",
	"aws_elasticache_cluster",
	"aws_redshift_cluster",
}

# finops-guard.yml -> guardrails.allowed_resource_types / forbidden_resource_types
# Gecersiz (liste olmayan) yapilandirma yok sayilir: varsayilan liste aynen gecerli kalir.
default allowed_types := set()

allowed_types := {t | some t in data.guardrails.allowed_resource_types} if is_array(data.guardrails.allowed_resource_types)

default extra_forbidden := set()

extra_forbidden := {t | some t in data.guardrails.forbidden_resource_types} if is_array(data.guardrails.forbidden_resource_types)

# Izin, varsayilan listeden dusurur; acikca yasaklanan tip ise izne ragmen yasak kalir.
forbidden_types := (default_forbidden - allowed_types) | extra_forbidden

deny contains msg if {
	some rc in input.resource_changes
	rc.type in forbidden_types
	some action in rc.change.actions
	action in {"create", "update"}
	msg := sprintf(
		"%s: resource type %s is forbidden by the cost guardrails (to allow it: finops-guard.yml -> guardrails.allowed_resource_types)",
		[rc.address, rc.type],
	)
}