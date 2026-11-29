#!/usr/bin/env python3
"""
scripts/google_tasks_bridge.py - Passerelle autonome avec Google Tasks API
Supporte :
- Authentification via token.json (local) ou variable GOOGLE_TASKS_TOKEN_JSON (Cloud / CI)
- Filtrage des tâches non terminées débutant par '[Antigravity]'
- Tri alphabétique par titre
- Commandes :
    --list              : Liste toutes les tâches [Antigravity] en attente
    --next              : Retourne la prochaine tâche au format JSON ({}) si aucune
    --complete <ID>     : Marque la tâche comme terminée (completed)
"""

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCOPES = ["https://www.googleapis.com/auth/tasks"]


def get_credentials():
    """Récupère les identifiants Google OAuth2 depuis l'environnement ou un fichier local."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = None
    token_path = os.path.join(PROJECT_ROOT, "token.json")
    env_token = os.environ.get("GOOGLE_TASKS_TOKEN_JSON")

    # 1. Mode Cloud / CI : variable d'environnement contenant le JSON du jeton
    if env_token:
        try:
            token_info = json.loads(env_token.strip())
            creds = Credentials.from_authorized_user_info(token_info, SCOPES)
        except Exception as exc:
            sys.stderr.write(f"[WARN] Impossible de charger GOOGLE_TASKS_TOKEN_JSON : {exc}\n")

    # 2. Mode Local : lecture du fichier token.json
    if not creds and os.path.exists(token_path):
        try:
            creds = Credentials.from_authorized_user_file(token_path, SCOPES)
        except Exception as exc:
            sys.stderr.write(f"[WARN] Impossible de lire token.json : {exc}\n")

    # 3. Rafraîchissement automatique du jeton expiré si un refresh_token est présent
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            if os.path.exists(token_path) and not env_token:
                with open(token_path, "w", encoding="utf-8") as f:
                    f.write(creds.to_json())
        except Exception as exc:
            sys.stderr.write(f"[WARN] Échec du rafraîchissement du token : {exc}\n")
            creds = None

    # 4. Mode interactif local si credentials.json est présent
    if not creds or not creds.valid:
        creds_path = os.path.join(PROJECT_ROOT, "credentials.json")
        if os.path.exists(creds_path):
            try:
                from google_auth_oauthlib.flow import InstalledAppFlow

                flow = InstalledAppFlow.from_client_secrets_file(creds_path, SCOPES)

                # Recherche d'un port local stable (8080 ou port dynamique)
                port = 8080
                try:
                    import socket
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                        s.bind(("localhost", port))
                except OSError:
                    port = 0

                auth_file = os.path.join(PROJECT_ROOT, ".auth_url.txt")

                class CustomPrompt:
                    def format(self, **kwargs):
                        url = kwargs.get("url", "")
                        with open(auth_file, "w", encoding="utf-8") as f:
                            f.write(url)
                        msg = (
                            "\n============================================================\n"
                            f"🔗 URL D'AUTHENTIFICATION GOOGLE TASKS :\n{url}\n"
                            "============================================================\n"
                        )
                        sys.stderr.write(msg)
                        sys.stderr.flush()
                        try:
                            os.system(f'start "" "{url}"')
                        except Exception:
                            pass
                        return msg

                creds = flow.run_local_server(
                    port=port,
                    authorization_prompt_message=CustomPrompt(),
                    open_browser=True,
                )
                with open(token_path, "w", encoding="utf-8") as f:
                    f.write(creds.to_json())
                sys.stderr.write(f"[INFO] Nouveau jeton généré et sauvegardé dans {token_path}\n")
                if os.path.exists(auth_file):
                    try:
                        os.remove(auth_file)
                    except Exception:
                        pass
            except Exception as exc:
                sys.stderr.write(f"[ERROR] Échec du flux interactif credentials.json : {exc}\n")
                creds = None

    return creds


def get_tasks_service(creds):
    """Initialise le client de l'API Google Tasks v1."""
    from googleapiclient.discovery import build

    return build("tasks", "v1", credentials=creds)


def fetch_antigravity_tasks(service) -> List[Dict[str, Any]]:
    """
    Récupère toutes les tâches non terminées commençant par '[Antigravity]'
    à travers toutes les listes de tâches, triées par ordre alphabétique.
    """
    all_tasks = []

    # Liste des TaskLists de l'utilisateur
    try:
        lists_res = service.tasklists().list(maxResults=50).execute()
        tasklists = lists_res.get("items", [])
    except Exception as exc:
        sys.stderr.write(f"[ERROR] Impossible de lister les tasklists : {exc}\n")
        tasklists = [{"id": "@default", "title": "Mes tâches"}]

    if not tasklists:
        tasklists = [{"id": "@default", "title": "Mes tâches"}]

    for tl in tasklists:
        tl_id = tl.get("id")
        page_token = None
        while True:
            try:
                res = (
                    service.tasks()
                    .list(
                        tasklist=tl_id,
                        showCompleted=False,
                        showHidden=False,
                        maxResults=100,
                        pageToken=page_token,
                    )
                    .execute()
                )
                items = res.get("items", [])
                for t in items:
                    title = t.get("title", "").strip()
                    status = t.get("status", "")
                    if status != "completed" and title.startswith("[Antigravity]"):
                        all_tasks.append(
                            {
                                "id": t.get("id"),
                                "tasklist_id": tl_id,
                                "tasklist_title": tl.get("title", ""),
                                "title": title,
                                "notes": t.get("notes", ""),
                                "updated": t.get("updated", ""),
                                "due": t.get("due", ""),
                            }
                        )

                page_token = res.get("nextPageToken")
                if not page_token:
                    break
            except Exception as exc:
                sys.stderr.write(f"[WARN] Erreur lecture tâches pour tasklist {tl_id} : {exc}\n")
                break

    # Tri par ordre alphabétique sur le titre
    all_tasks.sort(key=lambda x: x.get("title", "").lower())
    return all_tasks


def complete_task(service, task_id: str, tasklist_id: Optional[str] = None) -> bool:
    """Marque une tâche comme terminée (completed)."""
    target_tl = tasklist_id
    if not target_tl:
        # Recherche de la tasklist contenant cette tâche
        try:
            lists_res = service.tasklists().list(maxResults=50).execute()
            tasklists = lists_res.get("items", [])
        except Exception:
            tasklists = [{"id": "@default"}]

        for tl in tasklists:
            tl_id = tl.get("id")
            try:
                t = service.tasks().get(tasklist=tl_id, task=task_id).execute()
                if t:
                    target_tl = tl_id
                    break
            except Exception:
                continue

    if not target_tl:
        target_tl = "@default"

    try:
        task = service.tasks().get(tasklist=target_tl, task=task_id).execute()
        task["status"] = "completed"
        updated = service.tasks().update(tasklist=target_tl, task=task_id, body=task).execute()
        print(
            json.dumps(
                {
                    "status": "completed",
                    "id": task_id,
                    "tasklist_id": target_tl,
                    "title": updated.get("title", ""),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return True
    except Exception as exc:
        sys.stderr.write(f"[ERROR] Impossible de cocher la tâche {task_id} : {exc}\n")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Passerelle Google Tasks pour agents autonomes CaliPerf / Antigravity"
    )
    parser.add_argument("--list", action="store_true", help="Lister les tâches [Antigravity] non terminées")
    parser.add_argument(
        "--next", action="store_true", help="Afficher la prochaine tâche au format JSON"
    )
    parser.add_argument("--complete", type=str, metavar="TASK_ID", help="Cocher une tâche par son ID")

    args = parser.parse_args()

    # Si aucun argument fourni, afficher l'aide
    if not (args.list or args.next or args.complete):
        parser.print_help()
        sys.exit(0)

    creds = get_credentials()
    if not creds:
        error_payload = {
            "error": "Authentification Google Tasks impossible.",
            "message": "Fichier 'token.json' manquant ou variable 'GOOGLE_TASKS_TOKEN_JSON' non définie.",
            "hint": "Placez credentials.json / token.json à la racine ou exportez GOOGLE_TASKS_TOKEN_JSON.",
        }
        if args.next:
            print(json.dumps({}, ensure_ascii=False))
        else:
            print(json.dumps(error_payload, ensure_ascii=False, indent=2))
        sys.exit(1)

    service = get_tasks_service(creds)

    if args.complete:
        ok = complete_task(service, args.complete)
        sys.exit(0 if ok else 1)

    tasks = fetch_antigravity_tasks(service)

    if args.list:
        print(f"📋 {len(tasks)} tâche(s) [Antigravity] en attente :")
        for i, t in enumerate(tasks, 1):
            print(f"  {i}. [{t['id']}] {t['title']}")
            if t.get("notes"):
                print(f"     Notes : {t['notes']}")
        sys.exit(0)

    if args.next:
        if tasks:
            print(json.dumps(tasks[0], ensure_ascii=False, indent=2))
        else:
            print(json.dumps({}, ensure_ascii=False))
        sys.exit(0)


if __name__ == "__main__":
    main()
