# Agents Hub

*A live dashboard that shows what your Claude Code and Codex agents are doing. — [English version](README.md)*

Un tableau de bord qui montre en direct ce que font tes agents Claude Code et Codex.

## Pourquoi

Je n'arrivais pas à voir mes agents travailler, alors j'ai créé Agents Hub : un tableau de bord qui montre en direct ce que font mes agents Claude Code et Codex. C'est mon premier projet open source : je le partage pour que tout le monde puisse l'utiliser, l'adapter à ses besoins et régler les problèmes qu'il rencontre.

![Agents Hub](docs/screenshot.png)

## Ce qu'il fait

- Montre tes agents en direct : qui travaille, avec quel outil, sur quoi.
- Marche avec **Claude Code** et **Codex**, de la même façon.
- **Une fenêtre par tâche**, avec son titre en haut (« Projet · Titre »). Jamais deux fenêtres pour la même tâche.
- La fenêtre s'ouvre **seulement quand tu le demandes** (voir Utilisation). Le reste du temps, l'activité est enregistrée en arrière-plan : tout est là quand tu ouvres.
- Un scoreboard pour le reviewer : les bugs trouvés dans la tâche, sur 3 cycles de revue.
- Trois thèmes : Sombre (par défaut), Rose et Clair.

Le tableau de bord utilise automatiquement l’anglais si le navigateur est en anglais ; sinon, il conserve l’interface française. Les transcriptions et les demandes des agents gardent leur langue d’origine.

## Installation

Prérequis : macOS ou Linux, Python 3.8+, Claude Code et/ou Codex. Chrome est facultatif (sinon ton navigateur habituel est utilisé).

```sh
git clone https://github.com/marissa274/agents-hub
cd agents-hub
./install.sh
```

L'installation ne remplace rien de ce que tu as déjà et sauvegarde tes réglages avant de les modifier (dans `backups/`). Ensuite :

- **Claude Code** : redémarre-le.
- **Codex** (configuré automatiquement s'il est installé) : lance `codex`, tape `/hooks`, puis approuve les hooks d'Agents Hub. Codex ne les exécute qu'après ton accord.

### Linux

Testé pour l'instant sur :

| Distribution | Python | Affichage | Navigateur |
|---|---|---|---|
| Debian 12 (bookworm) | 3.11 | aucun | aucun |
| Ubuntu 26.04 LTS | 3.14 | XFCE | Brave 159 |
| Fedora 45 | 3.15 | XFCE | Chromium 159 |
| Arch Linux (janvier 2027) | 3.14 | XFCE | Chromium 159 |

L'installation, les hooks, le serveur et la désinstallation fonctionnent sur toutes. Avec un affichage, la fenêtre du hub s'ouvre, suit les agents en direct et ne s'ouvre jamais deux fois pour la même tâche ; sans affichage, le hub affiche son URL au lieu d'ouvrir une fenêtre. Ubuntu, Fedora et Arch ont été testées dans des conteneurs, avec un écran virtuel et des événements Claude Code simulés.

Si Google Chrome n'a jamais été ouvert sur ta machine, il affiche d'abord ses conditions d'utilisation : la fenêtre du hub n'apparaît qu'une fois que tu as répondu.

Sous Linux, le hub cherche un navigateur basé sur Chromium pour ouvrir sa fenêtre : Chrome (`google-chrome`, `google-chrome-stable`), Chromium (`chromium`, `chromium-browser`), Brave (`brave-browser`, et `brave` sur les distributions basées sur Arch) et Edge (`microsoft-edge`, `microsoft-edge-stable`). Si aucun d'eux n'est installé, ton navigateur par défaut est utilisé à la place.

Si tu le testes sur une autre distribution, ajoute-la à cette liste (voir [Contribuer](CONTRIBUTING.md)).

## Utilisation

| | Claude Code | Codex |
|---|---|---|
| Ouvrir la fenêtre de la tâche en cours | `/hub` | `$hub` |
| Ou simplement | « ouvre le hub » | « ouvre le hub » |

Tu peux aussi lancer `bin/hub` dans un terminal. Dire « utilise mes agents » fait travailler l'équipe **sans** ouvrir de fenêtre.

Dans Codex, la première fois, il te demande la permission de lancer le hub (il démarre un petit serveur et ouvre ton navigateur, ce qui sort de son bac à sable). Choisis « toujours autoriser » pour ne plus avoir à le refaire.

## Les agents

Agents Hub montre **tous** tes agents : ceux de ton projet et ceux de ton ordinateur. Il est aussi livré avec 6 agents de base, pour quand tu n'as pas les tiens :

- `product-manager` : transforme un besoin en user stories.
- `architecte` : prépare le plan technique avant le code.
- `ux-designer` : parcours, maquettes et accessibilité.
- `developpeur` : écrit le code et les correctifs, avec tests.
- `redacteur-doc` : documentation et notes de version.
- `reviewer` : chasse les bugs et marque des points.

### Ajouter tes propres agents

Un agent, c'est un simple fichier texte :

| | Claude Code | Codex |
|---|---|---|
| Pour un seul projet | `.claude/agents/mon-agent.md` | `.codex/agents/mon-agent.toml` |
| Pour tous tes projets | `~/.claude/agents/mon-agent.md` | `~/.codex/agents/mon-agent.toml` |

Exemple pour Claude Code :

```markdown
---
name: testeur
description: Écrit et lance les tests du projet.
---
Tu écris des tests clairs pour chaque fonctionnalité, puis tu les lances.
```

Exemple pour Codex :

```toml
name = "testeur"
description = "Écrit et lance les tests du projet."
developer_instructions = """
Tu écris des tests clairs pour chaque fonctionnalité, puis tu les lances.
"""
```

Redémarre Claude Code ou Codex pour qu'il voie le nouvel agent.

## Mettre à jour

```sh
cd agents-hub
git pull
./install.sh
```

Si le hub ouvert n'affiche pas les nouveautés, arrête son serveur (`pkill -f agents-hub/bin/server.py`), puis rouvre-le avec `/hub`.

## Vie privée

Tout reste sur ta machine : le hub n'écoute que sur `127.0.0.1` et n'envoie rien sur internet. Le dossier `logs/` contient tes messages et l'activité de tes agents : il est ignoré par git, ne le publie jamais.

## Désinstaller

```sh
./uninstall.sh
```

Retire les hooks, les agents et le skill installés (un fichier que tu as modifié est conservé). Tes logs et le dossier du projet ne sont pas touchés.

## Options et cas particuliers

- `./install.sh --no-codex` : n'installe rien pour Codex.
- `CODEX_HOME` et `CLAUDE_CONFIG_DIR` : si Codex ou Claude Code ne sont pas dans leur dossier habituel.
- Tu as déjà un skill `hub` à toi : il est conservé. Renomme-le puis relance `./install.sh` pour installer celui d'Agents Hub.
- Tu déplaces le dossier `agents-hub` : relance `./install.sh` (et `/hooks` dans Codex).
- Sans hooks approuvés, Codex reste suivi en lisant ses fichiers de session, avec un peu moins de détails.
- Windows n'est pas encore supporté.

## Contribuer

Les contributions sont bienvenues : signaler un bug, proposer une idée ou écrire du code. Lis [CONTRIBUTING.md](CONTRIBUTING.md) pour commencer, et regarde les issues marquées [`good first issue`](https://github.com/marissa274/agents-hub/labels/good%20first%20issue) pour un premier pas facile. Tu peux écrire en français ou en anglais.

Les questions et les idées vont dans les [Discussions](https://github.com/marissa274/agents-hub/discussions).

## Notre philosophie

Agents Hub est un projet communautaire, gratuit et open source.

Notre objectif est simple : rendre les outils de développement accessibles au plus grand nombre, favoriser l'apprentissage et encourager la collaboration. Son développement repose sur le partage des connaissances, l'entraide et les contributions de la communauté.

## Licence

Agents Hub est sous licence [GNU AGPL v3.0](LICENSE).

- ✅ Tu peux l'utiliser gratuitement, pour apprendre, enseigner, tes projets perso et au travail ; le copier, le modifier et partager tes versions.
- 🔁 Si tu partages une version modifiée, ou si tu la proposes comme service en ligne, tu dois publier tout son code source sous la même licence. Ainsi Agents Hub et toutes ses améliorations restent gratuits et ouverts pour tout le monde : personne ne peut en faire un produit fermé.

Le nom « Agents Hub » et son logo ne sont pas couverts par la licence : merci de ne pas les utiliser pour un autre produit. Pour toute question, contacte-moi sur [LinkedIn](https://www.linkedin.com/in/marissa-belle-bindeki-b32090333/).

Créé par [Marissabelle Bindeki](https://www.linkedin.com/in/marissa-belle-bindeki-b32090333/)
