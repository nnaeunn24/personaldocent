begin;
alter table public.final_comparisons alter column preference_reason drop not null;
commit;
