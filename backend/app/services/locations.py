"""Muassasa joyi: direktor saqlagan, Super Admin tasdig'ini kutayotgan so'rov (sql/089_location_approval.sql)."""

# businesses b ustidagi so'rovga qo'shiladigan ustun. moved_m — hozir ilovada turgan nuqtadan masofa (bo'lsa)
REQUEST_COLUMN = """(SELECT jsonb_build_object('id', q.id, 'status', q.status, 'region', q.region, 'city', q.city,
                   'address', q.address, 'lat', ST_Y(q.location::geometry), 'lng', ST_X(q.location::geometry),
                   'moved_m', round(ST_Distance(q.location, b.location))::int, 'submitted_at', q.submitted_at,
                   'reject_reason', q.reject_reason)
              FROM business_location_requests q WHERE q.business_id = b.id) AS location_request"""
