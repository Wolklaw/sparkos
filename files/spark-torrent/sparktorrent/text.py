"""Every sentence the interface shows, in English and in French. The PC's language picks the
table (lang.py); t('key', name=...) fills in the blanks."""

from .lang import ui_language

EN = {
    # header
    'status.idle': "NO DOWNLOADS",
    'status.quiet': "{n} IN THE LIST",
    'status.active': "{n} ACTIVE  ↓ {down}  ↑ {up}",
    'status.added': "ADDED: {name}",
    'status.exists': "ALREADY IN THE LIST: {name}",
    'status.finished': "FINISHED: {name}",
    'status.ratio': "STOPPED SHARING: {name}",
    'status.error': "ERROR: {name}",
    'status.settings': "SETTINGS",
    'status.choose_later': "CHOOSE ITS FILES LATER: {name}",

    # toolbar
    'tool.open': "Open .torrent",
    'tool.paste': "Paste magnet",
    'tool.pause': "Pause",
    'tool.resume': "Resume",
    'tool.remove': "Remove",
    'tool.show': "Show in folder",
    'tool.files': "Files",
    'tool.settings': "Settings",
    'menu.delete': "Remove and delete files",
    'open.title': "Open a .torrent file",
    'open.filter': "Torrent files",

    # the list
    'col.name': "NAME",
    'col.size': "SIZE",
    'col.progress': "DONE",
    'col.status': "STATUS",
    'col.down': "↓",
    'col.up': "↑",
    'col.eta': "LEFT",
    'col.ratio': "RATIO",
    'col.peers': "PEERS",
    'state.downloading': "Downloading",
    'state.seeding': "Sharing",
    'state.done': "Done",
    'state.paused': "Paused",
    'state.checking': "Checking",
    'state.metadata': "Getting file list",
    'state.choose': "Choose files",
    'state.error': "Error",
    'size.unknown': "…",
    'empty.heading': "NO DOWNLOADS YET",
    'empty.body': "Click a magnet link in Soot, open a .torrent file, or copy a magnet "
                  "link and press Ctrl+V here.",
    'footer.folder': "Saving to {folder}",
    'settings.closing': "WHEN YOU CLOSE THE WINDOW",
    'closing.body': "Closing the window stops every transfer; they carry on the next time "
                      "you open Spark Torrent.",

    # the add box
    'add.title': "Add a download",
    'add.heading': "ADD THIS DOWNLOAD?",
    'add.name': "NAME",
    'add.size': "SIZE",
    'add.size_files': "{size} in {files} files",
    'add.size_magnet': ("Not known yet. Nothing is downloaded until peers send the file list "
                        "and you choose files."),
    'add.folder': "SAVE TO",
    'add.change': "Change",
    'add.choose_title': "Save downloads to",
    'add.ok': "Download",
    'add.cancel': "Cancel",
    'add.files': "FILES",
    'add.space': "FREE SPACE",
    'add.space_free': "{free} free on this drive",
    'add.space_short': "Not enough space: it needs {size} and the drive has {free} free.",

    # choosing files
    'files.title': "Choose files",
    'files.heading': "WHICH FILES?",
    'files.body_first': "The file list came in. Nothing is downloaded until you choose.",
    'files.body': "Files you leave out stop downloading. What they already downloaded stays "
                  "on the disk.",
    'files.search': "SEARCH",
    'files.all': "All",
    'files.none': "None",
    'files.col_name': "FILE",
    'files.save': "Save",
    'files.summary': "{n} of {total} files, {size}",
    'files.free': "{free} free on this drive",
    'files.nothing': "No file chosen.",
    'files.too_big': "Not enough space: the files you chose need {size} and the drive has "
                     "{free} free.",

    # remove
    'remove.title': "Remove a download",
    'remove.ask': "Remove “{name}” from the list?",
    'remove.keep': "The files it downloaded stay where they are.",
    'delete.ask': "Remove “{name}” and delete its files?",
    'delete.detail': "The downloaded files are deleted for good, not moved to the Trash.",

    # paste
    'paste.title': "Paste a magnet link",
    'paste.none': "There is no magnet link on the clipboard.",
    'paste.none_detail': "Copy a link that starts with magnet:? first, then press "
                         "Paste magnet or Ctrl+V.",

    # problems with what was opened
    'bad.title': "Can't open this",
    'bad.no_hash': "This magnet link doesn't name a torrent (it has no xt=urn:btih part).",
    'bad.missing': "This file doesn't exist: {value}",
    'bad.too_big': "This file is too large to be a .torrent file: {value}",
    'bad.web': "Spark Torrent opens magnet links and .torrent files, not web addresses. "
               "Download the .torrent file first, then open it.",
    'bad.unknown': "Spark Torrent can't open this: {value}",
    'bad.torrent': "This is not a torrent file Spark Torrent can read.",
    'bad.add': "This download couldn't be added.",
    'folder.title': "Can't save there",
    'folder.body': "Spark Torrent can't write to {folder}.",
    'open_folder.title': "Can't show the folder",
    'open_folder.body': "Nothing opened {path}.",

    # settings
    'settings.heading': "SETTINGS",
    'settings.back': "Back",
    'settings.folder': "DOWNLOAD FOLDER",
    'settings.folder_body': "New downloads go here. Ones already in the list stay where "
                            "they are.",
    'settings.change': "Change",
    'settings.default': "Use Downloads",
    'settings.ask': "Ask before each download",
    'settings.ask_body': "Shows the name, the size, the files and the folder before "
                        "anything starts. When it is off, a magnet link gets all its files "
                        "if they fit on the drive.",
    'settings.ratio': "STOP SHARING",
    'settings.ratio_body': "Once a download is done, other people download from you. Spark "
                           "Torrent stops sharing it when you have uploaded this much of it. "
                           "Resume a download to share it again with no limit.",
    'ratio.0': "When done",
    'ratio.1': "At 1×",
    'ratio.2': "At 2×",
    'ratio.none': "Never",
    'settings.down': "DOWNLOAD SPEED",
    'settings.up': "UPLOAD SPEED",
    'limit.none': "No limit",
    'settings.port': "INCOMING CONNECTIONS",
    'settings.port_body': "Port {port}. The firewall blocks peers who reach you first, "
                          "which can slow downloads. To let them in, turn on the Spark "
                          "Torrent rule in Spark Firewall.",
}

FR = {
    'status.idle': "AUCUN TÉLÉCHARGEMENT",
    'status.quiet': "{n} DANS LA LISTE",
    'status.active': "{n} ACTIFS  ↓ {down}  ↑ {up}",
    'status.added': "AJOUTÉ : {name}",
    'status.exists': "DÉJÀ DANS LA LISTE : {name}",
    'status.finished': "TERMINÉ : {name}",
    'status.choose_later': "CHOISIR SES FICHIERS PLUS TARD : {name}",
    'status.ratio': "PARTAGE ARRÊTÉ : {name}",
    'status.error': "ERREUR : {name}",
    'status.settings': "PARAMÈTRES",

    'tool.open': "Ouvrir un .torrent",
    'tool.paste': "Coller un magnet",
    'tool.pause': "Pause",
    'tool.resume': "Reprendre",
    'tool.remove': "Retirer",
    'tool.show': "Afficher le dossier",
    'tool.files': "Fichiers",
    'tool.settings': "Paramètres",
    'menu.delete': "Retirer et supprimer les fichiers",
    'open.title': "Ouvrir un fichier .torrent",
    'open.filter': "Fichiers torrent",

    'col.name': "NOM",
    'col.size': "TAILLE",
    'col.progress': "FAIT",
    'col.status': "ÉTAT",
    'col.down': "↓",
    'col.up': "↑",
    'col.eta': "RESTE",
    'col.ratio': "RATIO",
    'col.peers': "PAIRS",
    'state.downloading': "Téléchargement",
    'state.seeding': "Partage",
    'state.done': "Terminé",
    'state.paused': "En pause",
    'state.checking': "Vérification",
    'state.metadata': "Liste des fichiers…",
    'state.choose': "Choisir les fichiers",
    'state.error': "Erreur",
    'size.unknown': "…",
    'empty.heading': "AUCUN TÉLÉCHARGEMENT POUR L'INSTANT",
    'empty.body': "Cliquez sur un lien magnet dans Soot, ouvrez un fichier .torrent, ou "
                  "copiez un lien magnet et appuyez sur Ctrl+V ici.",
    'footer.folder': "Enregistré dans {folder}",
    'settings.closing': "QUAND VOUS FERMEZ LA FENÊTRE",
    'closing.body': "Fermer la fenêtre arrête tous les transferts ; ils reprennent à la "
                      "prochaine ouverture de Spark Torrent.",

    'add.title': "Ajouter un téléchargement",
    'add.heading': "AJOUTER CE TÉLÉCHARGEMENT ?",
    'add.name': "NOM",
    'add.size': "TAILLE",
    'add.size_files': "{size} en {files} fichiers",
    'add.size_magnet': ("Pas encore connue. Rien n'est téléchargé avant que les pairs envoient "
                        "la liste et que vous choisissiez les fichiers."),
    'add.folder': "ENREGISTRER DANS",
    'add.change': "Changer",
    'add.choose_title': "Enregistrer les téléchargements dans",
    'add.ok': "Télécharger",
    'add.cancel': "Annuler",
    'add.files': "FICHIERS",
    'add.space': "ESPACE LIBRE",
    'add.space_free': "{free} libres sur ce disque",
    'add.space_short': "Pas assez d'espace : il faut {size} et le disque a {free} de libre.",

    'files.title': "Choisir les fichiers",
    'files.heading': "QUELS FICHIERS ?",
    'files.body_first': "La liste des fichiers est arrivée. Rien n'est téléchargé avant "
                        "votre choix.",
    'files.body': "Les fichiers que vous retirez arrêtent de se télécharger. Ce qu'ils ont "
                  "déjà téléchargé reste sur le disque.",
    'files.search': "CHERCHER",
    'files.all': "Tous",
    'files.none': "Aucun",
    'files.col_name': "FICHIER",
    'files.save': "Enregistrer",
    'files.summary': "{n} fichiers sur {total}, {size}",
    'files.free': "{free} libres sur ce disque",
    'files.nothing': "Aucun fichier choisi.",
    'files.too_big': "Pas assez d'espace : les fichiers choisis demandent {size} et le "
                     "disque a {free} de libre.",

    'remove.title': "Retirer un téléchargement",
    'remove.ask': "Retirer « {name} » de la liste ?",
    'remove.keep': "Les fichiers téléchargés restent où ils sont.",
    'delete.ask': "Retirer « {name} » et supprimer ses fichiers ?",
    'delete.detail': "Les fichiers téléchargés sont supprimés pour de bon, pas mis à la "
                     "corbeille.",

    'paste.title': "Coller un lien magnet",
    'paste.none': "Le presse-papiers ne contient pas de lien magnet.",
    'paste.none_detail': "Copiez d'abord un lien qui commence par magnet:?, puis appuyez "
                         "sur Coller un magnet ou Ctrl+V.",

    'bad.title': "Impossible d'ouvrir ceci",
    'bad.no_hash': "Ce lien magnet ne désigne aucun torrent (il n'a pas de partie "
                   "xt=urn:btih).",
    'bad.missing': "Ce fichier n'existe pas : {value}",
    'bad.too_big': "Ce fichier est trop gros pour être un fichier .torrent : {value}",
    'bad.web': "Spark Torrent ouvre les liens magnet et les fichiers .torrent, pas les "
               "adresses web. Téléchargez d'abord le fichier .torrent, puis ouvrez-le.",
    'bad.unknown': "Spark Torrent ne peut pas ouvrir ceci : {value}",
    'bad.torrent': "Ce n'est pas un fichier torrent que Spark Torrent peut lire.",
    'bad.add': "Ce téléchargement n'a pas pu être ajouté.",
    'folder.title': "Impossible d'enregistrer là",
    'folder.body': "Spark Torrent ne peut pas écrire dans {folder}.",
    'open_folder.title': "Impossible d'afficher le dossier",
    'open_folder.body': "Rien n'a ouvert {path}.",

    'settings.heading': "PARAMÈTRES",
    'settings.back': "Retour",
    'settings.folder': "DOSSIER DE TÉLÉCHARGEMENT",
    'settings.folder_body': "Les nouveaux téléchargements vont ici. Ceux déjà dans la liste "
                            "restent où ils sont.",
    'settings.change': "Changer",
    'settings.default': "Utiliser Téléchargements",
    'settings.ask': "Demander avant chaque téléchargement",
    'settings.ask_body': "Montre le nom, la taille, les fichiers et le dossier avant que rien ne "
                        "commence. Sinon, un lien magnet reçoit tous ses fichiers s'ils tiennent "
                        "sur le disque.",
    'settings.ratio': "ARRÊTER LE PARTAGE",
    'settings.ratio_body': "Une fois un téléchargement terminé, d'autres le téléchargent "
                           "depuis vous. Spark Torrent arrête de le partager quand vous en "
                           "avez envoyé autant. Reprenez un téléchargement pour le partager "
                           "de nouveau, sans limite.",
    'ratio.0': "Une fois fini",
    'ratio.1': "À 1×",
    'ratio.2': "À 2×",
    'ratio.none': "Jamais",
    'settings.down': "VITESSE DE TÉLÉCHARGEMENT",
    'settings.up': "VITESSE D'ENVOI",
    'limit.none': "Sans limite",
    'settings.port': "CONNEXIONS ENTRANTES",
    'settings.port_body': "Port {port}. Le pare-feu bloque les pairs qui vous contactent "
                          "en premier, ce qui peut ralentir les téléchargements. Pour les "
                          "laisser entrer, activez la règle Spark Torrent dans Spark Firewall.",
}

_TABLE = FR if ui_language() == 'fr' else EN


def t(key: str, **kw) -> str:
    text = _TABLE.get(key)
    if text is None:
        text = EN.get(key, key)
    return text.format(**kw) if kw else text
