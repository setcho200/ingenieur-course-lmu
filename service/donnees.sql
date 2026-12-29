-- « Nettoyer mes données » : l'espace où les pilotes déposent leur dossier (ingenieur/envoi.py). À coller en une fois
-- dans Supabase (SQL Editor, puis Run). On peut le relancer sans rien perdre.
--
-- La clé livrée avec l'appli est publique : seule, elle ne permet rien ici. Il faut un code, donné par le propriétaire.
-- Avec un code on peut DÉPOSER un fichier et demander s'il est bien arrivé. Personne ne peut lire, lister, remplacer ni
-- effacer un fichier depuis l'appli : seul le propriétaire du projet le peut, dans Supabase > Storage > donnees.
--
-- Donner un code :   insert into prive.codes_envoi (pour) values ('Prénom') returning code;
-- Retirer un code :  update prive.codes_envoi set actif = false where pour = 'Prénom';

create schema if not exists prive;                 -- jamais visible depuis l'extérieur
revoke all on schema prive from public;
grant usage on schema prive to anon, authenticated;

create table if not exists prive.codes_envoi (
  code text primary key default upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12)) check (code ~ '^[A-Z0-9]{12}$'),
  pour text not null,
  actif boolean not null default true,
  cree_le timestamptz not null default now()
);
revoke all on prive.codes_envoi from public, anon, authenticated;

-- 50 Mo par fichier : le maximum du forfait gratuit.
insert into storage.buckets (id, name, public, file_size_limit) values ('donnees', 'donnees', false, 50000000)
on conflict (id) do update set public = false, file_size_limit = 50000000;

-- Chemin attendu : CODE/nom-du-fichier. Le forfait gratuit garde 1 Go en tout : on s'arrête à 800 Mo.
create or replace function prive.depot_permis(p_chemin text) returns boolean
language sql stable security definer set search_path = '' as $$
  select p_chemin ~ '^[A-Z0-9]{12}/[A-Za-z0-9._-]{1,150}$'
    and exists (select 1 from prive.codes_envoi c where c.actif and c.code = split_part(p_chemin, '/', 1))
    and (select coalesce(sum((o.metadata ->> 'size')::bigint), 0) from storage.objects o where o.bucket_id = 'donnees') < 800000000;
$$;
revoke all on function prive.depot_permis(text) from public;
grant execute on function prive.depot_permis(text) to anon, authenticated;

drop policy if exists "deposer avec un code" on storage.objects;
create policy "deposer avec un code" on storage.objects for insert to anon, authenticated
  with check (bucket_id = 'donnees' and prive.depot_permis(name));

-- Avant d'effacer quoi que ce soit, l'appli vérifie que le fichier est là, entier. null = pas arrivé (ou code inconnu).
create or replace function public.depot_arrive(p_chemin text) returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object('taille', (o.metadata ->> 'size')::bigint, 'empreinte', trim(both '"' from o.metadata ->> 'eTag'))
  from storage.objects o
  where o.bucket_id = 'donnees' and o.name = p_chemin
    and exists (select 1 from prive.codes_envoi c where c.actif and c.code = split_part(p_chemin, '/', 1));
$$;
revoke all on function public.depot_arrive(text) from public;
grant execute on function public.depot_arrive(text) to anon, authenticated;

-- Pour refuser un mauvais code, ou un espace plein, avant de préparer le dossier.
create or replace function public.depot_possible(p_code text) returns text
language sql stable security definer set search_path = '' as $$
  select case when not exists (select 1 from prive.codes_envoi c where c.actif and c.code = p_code) then 'code'
              when not prive.depot_permis(p_code || '/x') then 'plein' else 'oui' end;
$$;
revoke all on function public.depot_possible(text) from public;
grant execute on function public.depot_possible(text) to anon, authenticated;
