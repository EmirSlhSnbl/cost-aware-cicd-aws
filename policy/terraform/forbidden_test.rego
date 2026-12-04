package terraform.forbidden_test

import rego.v1

plan(type) := {"resource_changes": [{
	"address": sprintf("%s.demo", [type]),
	"type": type,
	"change": {"actions": ["create"], "after": {}},
}]}

test_default_forbids_nat if {
	count(data.terraform.forbidden.deny) == 1 with input as plan("aws_nat_gateway")
}

test_default_allows_normal_types if {
	count(data.terraform.forbidden.deny) == 0 with input as plan("aws_s3_bucket")
}

test_allowed_type_passes if {
	count(data.terraform.forbidden.deny) == 0 with input as plan("aws_lb")
		with data.guardrails as {"allowed_resource_types": ["aws_lb"]}
}

test_allowing_one_type_does_not_free_others if {
	count(data.terraform.forbidden.deny) == 1 with input as plan("aws_nat_gateway")
		with data.guardrails as {"allowed_resource_types": ["aws_lb"]}
}

test_extra_forbidden_type_is_denied if {
	count(data.terraform.forbidden.deny) == 1 with input as plan("aws_s3_bucket")
		with data.guardrails as {"forbidden_resource_types": ["aws_s3_bucket"]}
}

test_explicit_forbid_beats_allow if {
	count(data.terraform.forbidden.deny) == 1 with input as plan("aws_lb")
		with data.guardrails as {"allowed_resource_types": ["aws_lb"], "forbidden_resource_types": ["aws_lb"]}
}

test_malformed_allow_list_is_ignored if {
	count(data.terraform.forbidden.deny) == 1 with input as plan("aws_lb")
		with data.guardrails as {"allowed_resource_types": "aws_lb"}
}

test_empty_guardrails_keep_defaults if {
	count(data.terraform.forbidden.deny) == 1 with input as plan("aws_lb")
		with data.guardrails as {}
}

test_destroy_is_always_allowed if {
	destroy := {"resource_changes": [{
		"address": "aws_lb.demo",
		"type": "aws_lb",
		"change": {"actions": ["delete"], "after": null},
	}]}
	count(data.terraform.forbidden.deny) == 0 with input as destroy
}

test_message_names_the_resource_and_the_fix if {
	some msg in data.terraform.forbidden.deny with input as plan("aws_lb")
	contains(msg, "aws_lb.demo")
	contains(msg, "guardrails.allowed_resource_types")
}