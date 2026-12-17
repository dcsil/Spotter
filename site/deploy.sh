#!/bin/sh
# Build the beta site and publish dist/ to the private S3 bucket.
# Requires AWS credentials that can write the bucket and invalidate CloudFront.
# BETA_SITE_BUCKET and BETA_SITE_DISTRIBUTION_ID come from the Terraform outputs
# beta_site_bucket and beta_site_distribution_id.
set -eu
cd "$(dirname "$0")"

if [ -z "${BETA_SITE_BUCKET:-}" ] || [ -z "${BETA_SITE_DISTRIBUTION_ID:-}" ]; then
	echo "Set BETA_SITE_BUCKET and BETA_SITE_DISTRIBUTION_ID from the Terraform outputs." >&2
	exit 1
fi

npm ci
npm run build

# Upload everything, drop objects that are gone, and give hashed assets a long cache.
aws s3 sync dist "s3://${BETA_SITE_BUCKET}" --delete \
	--cache-control "public,max-age=31536000,immutable"

# HTML must revalidate. A second copy overwrites only those objects so the
# delete pass above cannot remove the rest of the site.
aws s3 cp dist "s3://${BETA_SITE_BUCKET}" --recursive \
	--exclude "*" --include "*.html" \
	--cache-control "public,max-age=0,must-revalidate" \
	--metadata-directive REPLACE

aws cloudfront create-invalidation \
	--distribution-id "${BETA_SITE_DISTRIBUTION_ID}" \
	--paths "/*"
