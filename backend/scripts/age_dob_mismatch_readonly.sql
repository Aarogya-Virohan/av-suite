-- READ ONLY. Patients whose saved age and date of birth disagree by more than one year.
-- Shows what each screen printed before (age) and what it prints now (age from date of birth).
-- Run in the Supabase SQL editor (production). It changes nothing.
SELECT
    c.code || '-' || lpad(p.display_number::text, 6, '0')                       AS patient_id,
    trim(p.first_name || ' ' || coalesce(p.last_name, ''))                       AS patient,
    p.age                                                                        AS saved_age,
    p.date_of_birth,
    date_part('year', age((now() AT TIME ZONE 'Asia/Kolkata')::date, p.date_of_birth))::int AS age_from_date_of_birth,
    abs(date_part('year', age((now() AT TIME ZONE 'Asia/Kolkata')::date, p.date_of_birth))::int - p.age) AS years_apart,
    c.name                                                                       AS clinic,
    p.created_at::date                                                           AS added_on
FROM patients p
JOIN clinics c ON c.id = p.clinic_id
WHERE p.deleted_at IS NULL
  AND p.age IS NOT NULL
  AND p.date_of_birth IS NOT NULL
  AND p.date_of_birth <= (now() AT TIME ZONE 'Asia/Kolkata')::date
  AND abs(date_part('year', age((now() AT TIME ZONE 'Asia/Kolkata')::date, p.date_of_birth))::int - p.age) > 1
ORDER BY c.name, p.display_number;
