"""EN and FR text for the Spark Install window and its review sentences.

Every key has both languages (a test checks it). `t(key, lang, **fields)` picks the language:
the one passed in, else `lang.ui_language()` (SPARK_LANG, then the locale variables).
"""

import lang as _lang      # spark-common, vendored next to the package (build.sh)

EN = {
    # window chrome
    "window_title": "Spark Install",
    "back": "Back",
    "next": "Next",
    "connecting": "Connecting to the installer...",
    "connect_failed": ("The installer could not reach its backend. Restart the computer from "
                       "the USB stick and try again."),
    # the Failed page
    "failed_title": "The install did not finish",
    "failed_text": ("Your disk may have changed before it stopped. Send the logs below with a "
                    "bug report."),
    "failed_logs": "Logs",
    "failed_close": "Close",
    "lost_backend": "The installer lost its connection to its backend.",
    "install_failed": "The install stopped with an error.",
    "install_stalled": "The install has stopped reporting progress. It may be stuck.",
    "call_timeout": "The installer did not answer in time.",
    # review sentences (storage.py)
    "erase": "Erases everything on {disk} ({size})",
    "install_whole": "Installs SparkOS on {disk}",
    "install_free": "Installs SparkOS in the free space on {disk}",
    "shrink": "Shrinks {part} on {disk} from {old} to {new}",
    "delete": "Deletes {part} on {disk} ({size})",
    "encrypt": "Encrypts SparkOS with your passphrase. A lost passphrase means lost data.",
    "too_little": "Not enough space for SparkOS. It needs {required}; this choice leaves {free}.",
    "cant_shrink": "Windows says this partition can't shrink further.",
    "bitlocker": "BitLocker is on this partition. Turn off BitLocker in Windows first.",
    "locked": "This partition is encrypted and locked. Unlock it first.",
    "in_use": "The installer is on this partition.",
}

FR = {
    "window_title": "Spark Install",
    "back": "Retour",
    "next": "Suivant",
    "connecting": "Connexion à l'installateur...",
    "connect_failed": ("L'installateur n'a pas pu joindre son service. Redémarrez l'ordinateur "
                       "depuis la clé USB et réessayez."),
    "failed_title": "L'installation ne s'est pas terminée",
    "failed_text": ("Le disque a pu être modifié avant l'arrêt. Joignez les journaux ci-dessous "
                    "à un rapport de bogue."),
    "failed_logs": "Journaux",
    "failed_close": "Fermer",
    "lost_backend": "L'installateur a perdu sa connexion à son service.",
    "install_failed": "L'installation s'est arrêtée à cause d'une erreur.",
    "install_stalled": "L'installation ne signale plus sa progression. Elle est peut-être bloquée.",
    "call_timeout": "L'installateur n'a pas répondu à temps.",
    "erase": "Efface tout sur {disk} ({size})",
    "install_whole": "Installe SparkOS sur {disk}",
    "install_free": "Installe SparkOS dans l'espace libre sur {disk}",
    "shrink": "Réduit {part} sur {disk} de {old} à {new}",
    "delete": "Supprime {part} sur {disk} ({size})",
    "encrypt": "Chiffre SparkOS avec votre phrase secrète. Une phrase perdue signifie des données perdues.",
    "too_little": "Pas assez de place pour SparkOS. Il faut {required} ; ce choix en laisse {free}.",
    "cant_shrink": "Windows indique que cette partition ne peut pas être réduite davantage.",
    "bitlocker": "BitLocker est activé sur cette partition. Désactivez BitLocker dans Windows d'abord.",
    "locked": "Cette partition est chiffrée et verrouillée. Déverrouillez-la d'abord.",
    "in_use": "L'installateur se trouve sur cette partition.",
}

TABLES = {"en": EN, "fr": FR}


def table(language=None) -> dict:
    """The table for a language code; anything but 'fr' is English."""
    return TABLES.get(language or _lang.ui_language(), EN)


def t(key: str, language=None, **fields) -> str:
    text = table(language)[key]
    return text.format(**fields) if fields else text
