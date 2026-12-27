# Raw text, extractions and reports. Also the record of what has been processed.
resource "aws_s3_bucket" "data" {
  bucket = "${var.project}-data-${var.account_id}"
}

resource "aws_s3_bucket_public_access_block" "data" {
  bucket = aws_s3_bucket.data.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3vectors_vector_bucket" "main" {
  vector_bucket_name = "${var.project}-vectors-${var.account_id}"
}

# One vector per problem, claim or limitation.
# Filterable metadata set at write time: kind, source, item_id, published (yyyymmdd as a number).
resource "aws_s3vectors_index" "statements" {
  vector_bucket_name = aws_s3vectors_vector_bucket.main.vector_bucket_name
  index_name         = "statements"
  data_type          = "float32"
  dimension          = var.embedding_dimension
  distance_metric    = "cosine"

  # Returned with results but never used in filters. Changing this recreates the index.
  metadata_configuration {
    non_filterable_metadata_keys = ["text", "title", "url"]
  }
}
