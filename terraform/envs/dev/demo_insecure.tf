data "aws_iam_policy_document" "demo_overly_permissive" {
  statement {
    sid       = "DemoWildcardS3"
    actions   = ["s3:*"]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "demo_overly_permissive" {
  name        = "${local.name}-demo-insecure-policy"
  description = "Kasitli wildcard IAM politikasi (Checkov demo)"
  policy      = data.aws_iam_policy_document.demo_overly_permissive.json
}