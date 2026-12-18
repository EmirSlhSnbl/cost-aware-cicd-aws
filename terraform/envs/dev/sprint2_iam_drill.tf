data "aws_iam_policy_document" "sprint2_wildcard" {
  statement {
    sid       = "InsecureWildcardS3"
    actions   = ["s3:*"]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "sprint2_wildcard" {
  name        = "${local.name}-sprint2-insecure-drill"
  description = "Sprint 2 Checkov guvenlik tatbikati"
  policy      = data.aws_iam_policy_document.sprint2_wildcard.json
}
