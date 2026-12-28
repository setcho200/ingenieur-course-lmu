-- Le service en ligne de l'édition « en équipe » : à coller en une fois dans Supabase (SQL Editor, puis Run).
-- On peut le relancer sans rien perdre : il ne touche pas aux salles déjà créées.
--
-- Principe : la clé livrée avec l'appli est publique. Ce sont donc les règles ci-dessous qui protègent les données :
-- sans être membre d'une salle, on ne lit rien et on n'écrit rien. Toutes les écritures passent par les fonctions.
-- Dans une salle, tout le monde a les mêmes droits. Une seule exception : on ne peut désigner que SON PC comme PC
-- central, et lui seul accepte ou refuse les questions envoyées à son IA.

create schema if not exists prive;                 -- jamais visible depuis l'extérieur
revoke all on schema prive from public;
grant usage on schema prive to authenticated;

create table if not exists public.salles (
  id uuid primary key default gen_random_uuid(),
  nom text not null check (char_length(nom) between 1 and 60),
  code text not null unique,                       -- l'invitation
  central uuid references auth.users (id) on delete set null,
  mode_ia text not null default 'valide' check (mode_ia in ('valide', 'seul')),
  cree_le timestamptz not null default now()
);

create table if not exists public.membres (
  salle uuid not null references public.salles (id) on delete cascade,
  utilisateur uuid not null references auth.users (id) on delete cascade,
  nom text not null,
  depuis timestamptz not null default now(),
  primary key (salle, utilisateur)
);
create index if not exists membres_utilisateur on public.membres (utilisateur);

-- Plannings, dashboards, disposition des tuiles, dernier état connu de la course : un document par clé.
create table if not exists public.documents (
  salle uuid not null references public.salles (id) on delete cascade,
  cle text not null check (cle ~ '^[a-z]+(:[A-Za-z0-9_-]{1,40})?$'),
  contenu jsonb,                                   -- null = supprimé
  version integer not null default 1,
  par uuid references auth.users (id) on delete set null,
  modifie_le timestamptz not null default now(),
  primary key (salle, cle)
);

create table if not exists public.questions (
  id bigint generated always as identity primary key,
  salle uuid not null references public.salles (id) on delete cascade,
  de uuid references auth.users (id) on delete set null,
  nom text not null,
  texte text not null check (char_length(texte) between 1 and 1000),
  donnees text check (char_length(donnees) <= 40000),      -- les chiffres que l'IA doit voir
  etat text not null default 'attente' check (etat in ('attente', 'acceptee', 'refusee', 'repondue', 'annulee')),
  reponse text check (char_length(reponse) <= 8000),
  posee_le timestamptz not null default now()
);
create index if not exists questions_salle on public.questions (salle, id desc);

-- ------------------------------------------------------------------ qui peut lire
create or replace function prive.est_membre(p_salle uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.membres m where m.salle = p_salle and m.utilisateur = (select auth.uid()));
$$;

-- « salle:<id> » -> est-ce une salle dont je suis membre ? Un nom de canal mal écrit donne non, pas une erreur.
create or replace function prive.canal_permis(p_canal text) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.membres m
                 where 'salle:' || m.salle::text = p_canal and m.utilisateur = (select auth.uid()));
$$;

alter table public.salles enable row level security;
alter table public.membres enable row level security;
alter table public.documents enable row level security;
alter table public.questions enable row level security;

drop policy if exists "membres" on public.salles;
create policy "membres" on public.salles for select to authenticated using (prive.est_membre(id));
drop policy if exists "membres" on public.membres;
create policy "membres" on public.membres for select to authenticated using (prive.est_membre(salle));
drop policy if exists "membres" on public.documents;
create policy "membres" on public.documents for select to authenticated using (prive.est_membre(salle));
drop policy if exists "membres" on public.questions;
create policy "membres" on public.questions for select to authenticated using (prive.est_membre(salle));

revoke all on public.salles, public.membres, public.documents, public.questions from anon, authenticated;
grant select on public.salles, public.membres, public.documents, public.questions to authenticated;

-- Le direct : seuls les membres écoutent le canal de leur salle et y parlent.
drop policy if exists "ecouter sa salle" on realtime.messages;
create policy "ecouter sa salle" on realtime.messages for select to authenticated
  using (prive.canal_permis((select realtime.topic())));
drop policy if exists "parler dans sa salle" on realtime.messages;
create policy "parler dans sa salle" on realtime.messages for insert to authenticated
  with check (prive.canal_permis((select realtime.topic())));

-- ------------------------------------------------------------------ ce que l'appli peut demander
create or replace function prive.exiger_membre(p_salle uuid) returns void
language plpgsql stable security definer set search_path = '' as $$
begin
  if not prive.est_membre(p_salle) then
    raise exception 'Tu n''es pas dans cette équipe.' using errcode = '42501';
  end if;
end $$;

-- Le nom affiché vient du compte Discord, jamais de l'appli : personne ne peut se faire passer pour un autre.
create or replace function prive.mon_nom() returns text
language sql stable security definer set search_path = '' as $$
  select left(coalesce(nullif(trim(u.raw_user_meta_data -> 'custom_claims' ->> 'global_name'), ''),
                       nullif(trim(u.raw_user_meta_data ->> 'full_name'), ''),
                       nullif(trim(u.raw_user_meta_data ->> 'name'), ''), 'Pilote'), 40)
  from auth.users u where u.id = (select auth.uid());
$$;

create or replace function public.creer_salle(p_nom text) returns uuid
language plpgsql security definer set search_path = '' as $$
declare
  v_id uuid;
  v_moi uuid := auth.uid();
  v_lettres constant text := 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';     -- sans 0, O, 1, I : faciles à confondre
  v_code text := '';
  v_hasard bytea := decode(replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''), 'hex');
begin
  if v_moi is null then raise exception 'Connecte-toi d''abord.' using errcode = '42501'; end if;
  if (select count(*) from public.membres where utilisateur = v_moi) >= 20 then
    raise exception 'Tu es déjà dans 20 équipes : quittes-en une.' using errcode = 'P0001';
  end if;
  for i in 0..4 loop        -- dix lettres au hasard ; les octets 6 et 8 d'un uuid ne le sont pas entièrement
    v_code := v_code || substr(v_lettres, 1 + get_byte(v_hasard, i) % 32, 1)
                     || substr(v_lettres, 1 + get_byte(v_hasard, 16 + i) % 32, 1);
  end loop;
  insert into public.salles (nom, code, central) values (trim(p_nom), v_code, v_moi) returning id into v_id;
  insert into public.membres (salle, utilisateur, nom) values (v_id, v_moi, prive.mon_nom());
  return v_id;
end $$;

create or replace function public.rejoindre_salle(p_code text) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_id uuid;
begin
  if auth.uid() is null then raise exception 'Connecte-toi d''abord.' using errcode = '42501'; end if;
  select id into v_id from public.salles where code = upper(regexp_replace(p_code, '[^A-Za-z0-9]', '', 'g'));
  if v_id is null then raise exception 'Ce code ne correspond à aucune équipe.' using errcode = 'P0001'; end if;
  if (select count(*) from public.membres where salle = v_id and utilisateur <> auth.uid()) >= 20 then
    raise exception 'Cette équipe est complète.' using errcode = 'P0001';
  end if;
  insert into public.membres (salle, utilisateur, nom) values (v_id, auth.uid(), prive.mon_nom())
    on conflict (salle, utilisateur) do update set nom = excluded.nom;
  return v_id;
end $$;

-- Le dernier qui part ferme l'équipe : ses plannings et ses questions sont effacés.
create or replace function public.quitter_salle(p_salle uuid) returns void
language plpgsql security definer set search_path = '' as $$
begin
  delete from public.membres where salle = p_salle and utilisateur = auth.uid();
  if not found then return; end if;
  update public.salles set central = null where id = p_salle and central = auth.uid();
  delete from public.salles s where s.id = p_salle and not exists (select 1 from public.membres m where m.salle = s.id);
end $$;

-- « Mon PC porte l'IA de l'équipe » : on ne désigne que soi-même, car c'est son propre abonnement qui sert.
create or replace function public.devenir_central(p_salle uuid, p_mode text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  perform prive.exiger_membre(p_salle);
  update public.salles set central = auth.uid(), mode_ia = p_mode where id = p_salle;
end $$;

-- p_version : la version que l'appli avait sous les yeux (0 = nouveau). Si quelqu'un a écrit entre-temps, rien n'est
-- écrasé : « ecrit » vaut faux et la version de l'autre est renvoyée. p_version null = écrire quoi qu'il arrive.
create or replace function public.ecrire_document(p_salle uuid, p_cle text, p_contenu jsonb, p_version integer default null)
returns table (ecrit boolean, contenu jsonb, version integer)
language plpgsql security definer set search_path = '' as $$
declare d public.documents;
begin
  perform prive.exiger_membre(p_salle);
  if octet_length(p_contenu::text) > 400000 then
    raise exception 'Document trop lourd.' using errcode = 'P0001';
  end if;
  if jsonb_typeof(p_contenu) = 'null' then p_contenu := null; end if;
  select * into d from public.documents x where x.salle = p_salle and x.cle = p_cle for update;
  if not found then
    if (select count(*) from public.documents x where x.salle = p_salle) >= 200 then
      raise exception 'Trop de documents dans cette équipe.' using errcode = 'P0001';
    end if;
    insert into public.documents as x (salle, cle, contenu, par) values (p_salle, p_cle, p_contenu, auth.uid())
      on conflict (salle, cle) do nothing returning x.* into d;
    if found then return query select true, d.contenu, d.version; return; end if;
    select * into d from public.documents x where x.salle = p_salle and x.cle = p_cle;    -- créé au même instant
    return query select false, d.contenu, d.version; return;
  end if;
  if p_version is not null and p_version <> d.version then
    return query select false, d.contenu, d.version; return;
  end if;
  update public.documents x set contenu = p_contenu, version = x.version + 1, par = auth.uid(), modifie_le = now()
    where x.salle = p_salle and x.cle = p_cle returning x.* into d;
  return query select true, d.contenu, d.version;
end $$;

-- p_reponse remplie : le PC central publie une question qu'il a posée lui-même, avec sa réponse.
create or replace function public.poser_question(p_salle uuid, p_texte text, p_donnees text default null, p_reponse text default null)
returns bigint language plpgsql security definer set search_path = '' as $$
declare v_id bigint; s public.salles;
begin
  perform prive.exiger_membre(p_salle);
  select * into s from public.salles where id = p_salle;
  if p_reponse is not null then
    if s.central is distinct from auth.uid() then
      raise exception 'Seul le PC central publie une réponse.' using errcode = '42501';
    end if;
  elsif s.central is null then
    raise exception 'Aucun PC central dans cette équipe.' using errcode = 'P0001';
  elsif s.mode_ia = 'seul' and s.central <> auth.uid() then
    raise exception 'Dans cette équipe, seul le PC central interroge l''IA.' using errcode = 'P0001';
  elsif (select count(*) from public.questions q where q.salle = p_salle and q.de = auth.uid() and q.etat = 'attente') >= 5 then
    raise exception 'Tu as déjà 5 questions en attente.' using errcode = 'P0001';
  end if;
  delete from public.questions q where q.salle = p_salle and q.posee_le < now() - interval '30 days';
  insert into public.questions (salle, de, nom, texte, donnees, reponse, etat)
    values (p_salle, auth.uid(), (select m.nom from public.membres m where m.salle = p_salle and m.utilisateur = auth.uid()),
            p_texte, p_donnees, p_reponse, case when p_reponse is null then 'attente' else 'repondue' end)
    returning id into v_id;
  return v_id;
end $$;

-- attente -> acceptee ou refusee ; acceptee -> repondue : le PC central. attente -> annulee : celui qui a posé la question.
-- Renvoie faux si la question n'était plus dans l'état attendu (déjà traitée ailleurs).
create or replace function public.traiter_question(p_id bigint, p_etat text, p_reponse text default null)
returns boolean language plpgsql security definer set search_path = '' as $$
declare q public.questions; v_central uuid;
begin
  select * into q from public.questions where id = p_id for update;
  if not found then return false; end if;
  perform prive.exiger_membre(q.salle);
  select central into v_central from public.salles where id = q.salle;
  if p_etat = 'annulee' then
    if q.de is distinct from auth.uid() then raise exception 'Ce n''est pas ta question.' using errcode = '42501'; end if;
  elsif v_central is distinct from auth.uid() then
    raise exception 'Seul le PC central traite les questions.' using errcode = '42501';
  end if;
  if not ((q.etat = 'attente' and p_etat in ('acceptee', 'refusee', 'annulee')) or (q.etat = 'acceptee' and p_etat = 'repondue')) then
    return false;
  end if;
  update public.questions set etat = p_etat, reponse = coalesce(p_reponse, reponse),
    donnees = case when p_etat = 'acceptee' then donnees end where id = p_id;       -- les chiffres ne servent plus ensuite
  return true;
end $$;

-- « Supprimer mon compte » : tout ce qui porte mon nom part avec.
create or replace function public.supprimer_mon_compte() returns void
language plpgsql security definer set search_path = '' as $$
declare s uuid;
begin
  if auth.uid() is null then raise exception 'Connecte-toi d''abord.' using errcode = '42501'; end if;
  for s in select salle from public.membres where utilisateur = auth.uid() loop perform public.quitter_salle(s); end loop;
  delete from public.questions where de = auth.uid();
  delete from auth.users where id = auth.uid();
end $$;

revoke all on all functions in schema prive from public, anon;
grant execute on function prive.est_membre(uuid), prive.canal_permis(text) to authenticated;
revoke all on function public.creer_salle(text), public.rejoindre_salle(text), public.quitter_salle(uuid),
  public.devenir_central(uuid, text), public.ecrire_document(uuid, text, jsonb, integer),
  public.poser_question(uuid, text, text, text), public.traiter_question(bigint, text, text),
  public.supprimer_mon_compte() from public, anon;
grant execute on function public.creer_salle(text), public.rejoindre_salle(text), public.quitter_salle(uuid),
  public.devenir_central(uuid, text), public.ecrire_document(uuid, text, jsonb, integer),
  public.poser_question(uuid, text, text, text), public.traiter_question(bigint, text, text),
  public.supprimer_mon_compte() to authenticated;
