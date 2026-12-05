"""Every word the polkit window and the greeter show, in English and French. t(key, **values)
picks the PC's language (lang.ui_language)."""

from .lang import ui_language

TEXT = {
    # polkit window
    'auth.title': ('AUTHENTICATION REQUIRED', 'AUTHENTIFICATION REQUISE'),
    'auth.asking': ('{who} wants to do this', '{who} veut faire ceci'),
    'auth.program': ('PROGRAM', 'PROGRAMME'),
    'auth.command': ('COMMAND', 'COMMANDE'),
    'auth.action': ('ACTION', 'ACTION'),
    'auth.as': ('AUTHENTICATE AS', "S'AUTHENTIFIER EN TANT QUE"),
    'auth.password': ('Password', 'Mot de passe'),
    'auth.unknown_program': ('an unknown program', 'un programme inconnu'),
    'auth.ok': ('AUTHENTICATE', "S'AUTHENTIFIER"),
    'auth.cancel': ('CANCEL', 'ANNULER'),
    'auth.wrong': ('That password did not work. Try again.',
                   "Ce mot de passe n'a pas fonctionné. Réessayez."),
    'auth.checking': ('Checking...', 'Vérification...'),
    'auth.no_message': ('This program needs your permission.',
                        'Ce programme a besoin de votre permission.'),
    'auth.you': ('{name} (you)', '{name} (vous)'),
    # greeter
    'greet.title': ('SIGN IN', 'OUVERTURE DE SESSION'),
    'greet.user': ('USER', 'UTILISATEUR'),
    'greet.session': ('SESSION', 'SESSION'),
    'greet.password': ('Password', 'Mot de passe'),
    'greet.sign_in': ('SIGN IN', 'SE CONNECTER'),
    'greet.back': ('BACK', 'RETOUR'),
    'greet.wrong': ('That did not work. Try again.', "Ça n'a pas fonctionné. Réessayez."),
    'greet.failed': ('Could not start the session: {why}',
                     'Impossible de démarrer la session : {why}'),
    'greet.no_users': ('No users on this PC.', 'Aucun utilisateur sur ce PC.'),
    'greet.suspend': ('SLEEP', 'VEILLE'),
    'greet.reboot': ('RESTART', 'REDÉMARRER'),
    'greet.poweroff': ('SHUT DOWN', 'ÉTEINDRE'),
    'greet.no_daemon': ('The sign-in service is not answering.',
                        "Le service d'ouverture de session ne répond pas."),
    'greet.waiting': ('Checking...', 'Vérification...'),
    'greet.other': ('Other user...', 'Autre utilisateur...'),
    'greet.name': ('User name', "Nom d'utilisateur"),
    'greet.power_failed': ('{what} did not work.', "{what} n'a pas fonctionné."),
    # greeter: the session did not start
    'greet.nostart.title': ("SPARK DIDN'T START", "SPARK N'A PAS DÉMARRÉ"),
    'greet.nostart.body': ('Your session closed {count} times in a row right after it started.',
                           'Votre session s\'est fermée {count} fois de suite juste après son démarrage.'),
    'greet.nostart.retry': ('TRY AGAIN', 'RÉESSAYER'),
    'greet.nostart.previous': ('START THE PREVIOUS VERSION', 'DÉMARRER LA VERSION PRÉCÉDENTE'),
    'greet.nostart.previous_note': ('Restarts once into the version before the last update. '
                                    'The next restart after that goes back to the current one.',
                                    'Redémarre une fois dans la version d\'avant la dernière mise à jour. '
                                    'Le redémarrage suivant revient à la version actuelle.'),
    'greet.nostart.log': ('SHOW THE LOG', 'AFFICHER LE JOURNAL'),
    'greet.nostart.hide_log': ('HIDE THE LOG', 'MASQUER LE JOURNAL'),
    'greet.nostart.no_log': ('No log was kept.', "Aucun journal n'a été conservé."),
    'greet.nostart.previous_failed': ('The previous version could not be started: {why}',
                                      "La version précédente n'a pas pu démarrer : {why}"),
    # portal backend (spark-portal)
    'portal.allow': ('ALLOW', 'AUTORISER'),
    'portal.deny': ('DENY', 'REFUSER'),
    'portal.cancel': ('CANCEL', 'ANNULER'),
    'portal.app': ('An app', 'Une application'),
    'portal.account.title': ('SHARE YOUR NAME', 'PARTAGER VOTRE NOM'),
    'portal.account.body': ('{app} wants your name and picture.',
                            '{app} veut votre nom et votre image.'),
    'portal.account.reason': ('Reason: {reason}', 'Raison : {reason}'),
    'portal.launcher.title': ('ADD TO APPS', 'AJOUTER AUX APPLICATIONS'),
    'portal.launcher.body': ('{app} wants to add a launcher to your apps.',
                             '{app} veut ajouter un lanceur à vos applications.'),
    'portal.launcher.name': ('NAME', 'NOM'),
    'portal.launcher.site': ('Address: {target}', 'Adresse : {target}'),
    'portal.launcher.add': ('ADD', 'AJOUTER'),
    'portal.print.title': ('PRINT', 'IMPRIMER'),
    'portal.print.printer': ('PRINTER', 'IMPRIMANTE'),
    'portal.print.copies': ('COPIES', 'COPIES'),
    'portal.print.none': ('No printer is set up.', "Aucune imprimante n'est configurée."),
    'portal.print.go': ('PRINT', 'IMPRIMER'),
}


def t(key: str, language=None, **values) -> str:
    en, fr = TEXT[key]
    text = fr if (language or ui_language()) == 'fr' else en
    return text.format(**values) if values else text
