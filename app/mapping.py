"""
Maps each CUCM bulk-export CSV (and .lua script) filename to a
(chapter, subsection) pair in the as-built document.

Chapters mirror the CUCM 15 Admin top-nav dropdowns, in nav order.
Subsection order within a chapter is the order entries are listed below.

Ambiguous mappings carry a one-line comment explaining the judgment call.
Anything not listed here (and not caught by a fallback rule in parsing.py)
lands in the "Appendix: Uncategorized Data" chapter.
"""

CHAPTERS = [
    "System",
    "Call Routing",
    "Media Resources",
    "Advanced Features",
    "Device",
    "Application",
    "User Management",
    "Bulk Administration",
]

APPENDIX_CHAPTER = "Appendix: Uncategorized Data"

# filename (no path) -> (chapter, subsection, title)
# "title" is the human label shown as the table heading; usually == subsection
# but a few chapters group several CSVs under one subsection (e.g. several
# Security-related CSVs all land under System / Security).
MAPPING = {
    # ---------------- System ----------------
    "server.csv": ("System", "Server"),
    "callmanager.csv": ("System", "Cisco Unified CM"),
    "callmanagergroup.csv": ("System", "Cisco Unified CM Group"),
    "presencegrp.csv": ("System", "Presence Redundancy Groups"),  # also used by User Mgmt assign-presence; kept here as primary config object
    "phonentpreference.csv": ("System", "Phone NTP Reference"),
    "datetimegroup.csv": ("System", "Date/Time Group"),
    # BLF Presence Group: no distinct CSV found in this export; presencegrp.csv covers Presence Groups overall.
    "region.csv": ("System", "Region Information"),
    "devicepool.csv": ("System", "Device Pool"),
    "devicemobilitygroup.csv": ("System", "Device Mobility"),
    "devicemobilityinfo.csv": ("System", "Device Mobility"),
    "dhcpserver.csv": ("System", "DHCP"),
    "dhcpsubnet.csv": ("System", "DHCP"),
    "ldapauth.csv": ("System", "LDAP"),
    "ldapdir.csv": ("System", "LDAP"),
    "ldapsystem.csv": ("System", "LDAP"),
    "ldapsearch.csv": ("System", "LDAP"),
    "ldapcustomfilter.csv": ("System", "LDAP"),
    "location.csv": ("System", "Location Info"),
    "locationedge.csv": ("System", "Location Info"),
    "mlppdomain.csv": ("System", "MLPP"),
    "physicallocation.csv": ("System", "Physical Location"),
    "srst.csv": ("System", "SRST"),
    "enterpriseparameter.csv": ("System", "Enterprise Parameters"),
    "enterprisephoneconfigxml.csv": ("System", "Enterprise Phone Configuration"),
    "serviceparameter.csv": ("System", "Service Parameters"),
    # Security: certificate + credential policy + security profiles all grouped under System/Security
    "certificate.csv": ("System", "Security"),
    "credpolicy.csv": ("System", "Security"),
    "credpolicydef.csv": ("System", "Security"),
    "securityprofile.csv": ("System", "Security"),
    "cumaserversecurityprofile.csv": ("System", "Security"),
    "safsecurityprofile.csv": ("System", "Security"),
    "applicationserver.csv": ("System", "Application Server"),
    "ucservice.csv": ("System", "Licensing"),  # UC Service records (e.g. license/CUCM manager service defs); closest fit in this export is Licensing
    "geolocationconfiguration.csv": ("System", "Geolocation Configuration"),
    "geolocationfilter.csv": ("System", "Geolocation Filter"),

    # ---------------- Call Routing ----------------
    "aargroup.csv": ("Call Routing", "AAR Group"),
    "applicationdialrule.csv": ("Call Routing", "Dial Rules"),
    "directorylookupdialrules.csv": ("Call Routing", "Dial Rules"),
    "sipdialrules.csv": ("Call Routing", "Dial Rules"),
    "routefilter.csv": ("Call Routing", "Route Filter"),
    "routegroup.csv": ("Call Routing", "Route/Hunt"),
    "routelist.csv": ("Call Routing", "Route/Hunt"),
    "routepattern.csv": ("Call Routing", "Route/Hunt"),
    "huntlist.csv": ("Call Routing", "Route/Hunt"),
    "huntpilot.csv": ("Call Routing", "Route/Hunt"),
    "linegroup.csv": ("Call Routing", "Route/Hunt"),
    "localroutegroup.csv": ("Call Routing", "Route/Hunt"),
    "siproutepattern.csv": ("Call Routing", "SIP Route Pattern"),
    "css.csv": ("Call Routing", "Class of Control"),
    "partition.csv": ("Call Routing", "Class of Control"),
    "blocklearnedpatterns.csv": ("Call Routing", "Class of Control"),  # ILS-learned pattern blocking is a class-of-control style filter
    "intercomcss.csv": ("Call Routing", "Intercom"),
    "intercomdn.csv": ("Call Routing", "Intercom"),
    "intercomroutepartition.csv": ("Call Routing", "Intercom"),
    "intercomtranslationpattern.csv": ("Call Routing", "Intercom"),
    "clientmattercodes.csv": ("Call Routing", "Client Matter Codes"),
    "forcedauthorizationcodes.csv": ("Call Routing", "Forced Authorization Codes"),
    "calledpartytranspattern.csv": ("Call Routing", "Translation Pattern"),
    "callingpartytranspattern.csv": ("Call Routing", "Translation Pattern"),
    "translationpattern.csv": ("Call Routing", "Translation Pattern"),
    "callpark.csv": ("Call Routing", "Call Park"),
    "directedcallpark.csv": ("Call Routing", "Directed Call Park"),
    "callpickupgroup.csv": ("Call Routing", "Call Pickup Group"),
    "directorynumber.csv": ("Call Routing", "Directory Number"),
    "meetmenumber.csv": ("Call Routing", "Meet-Me Number/Pattern"),
    "conferencenow.csv": ("Call Routing", "Conference Now"),
    "transformationprofile.csv": ("Call Routing", "Transformation"),
    "mobilityprofile.csv": ("Call Routing", "Mobility"),
    "handoffconfiguration.csv": ("Call Routing", "Mobility"),
    "remotedestination.csv": ("Call Routing", "Mobility"),  # remote destinations are configured under Mobility in Admin
    "logicalpartitionpolicyconfiguration.csv": ("Call Routing", "Logical Partition Policy Configuration"),
    "externalcallcontrolprofile.csv": ("Call Routing", "External Call Control Profile"),
    "ccdadvertisingservice.csv": ("Call Routing", "Call Control Discovery"),
    "ccdfeatureconfig.csv": ("Call Routing", "Call Control Discovery"),
    "ccdpartition.csv": ("Call Routing", "Call Control Discovery"),
    "ccdrequestingservice.csv": ("Call Routing", "Call Control Discovery"),
    "hosteddngroup.csv": ("Call Routing", "Global Dial Plan Replication"),
    "hosteddnpatterns.csv": ("Call Routing", "Global Dial Plan Replication"),
    "remotecluster.csv": ("Call Routing", "Global Dial Plan Replication"),
    "rsrcprioritynamespace.csv": ("Call Routing", "Route/Hunt"),  # resource priority namespace is attached to route/hunt objects for MLPP
    "rsrcprioritynamespacelist.csv": ("Call Routing", "Route/Hunt"),

    # ---------------- Media Resources ----------------
    "annunciator.csv": ("Media Resources", "Annunciator"),
    "ivr.csv": ("Media Resources", "Interactive Voice Response"),
    "conferencebridge.csv": ("Media Resources", "Conference Bridge"),
    "mediaterminationpoint.csv": ("Media Resources", "Media Termination Point"),
    "musiconholdserver.csv": ("Media Resources", "Music On Hold Server"),
    "videoonholdserver.csv": ("Media Resources", "Video On Hold Server"),
    "transcoder.csv": ("Media Resources", "Transcoder"),
    "mediaresourcegroup.csv": ("Media Resources", "Media Resource Group"),
    "mediaresourcegrouplist.csv": ("Media Resources", "Media Resource Group List"),
    "mobilevoiceaccess.csv": ("Media Resources", "Mobile Voice Access"),
    "recprofile.csv": ("Media Resources", "Announcement"),  # recording/announcement profile, closest Admin menu match

    # ---------------- Advanced Features ----------------
    "voicemailpilot.csv": ("Advanced Features", "Voice Mail"),
    "voicemailport.csv": ("Advanced Features", "Voice Mail"),
    "voicemailprofile.csv": ("Advanced Features", "Voice Mail"),
    "messagewaitingnumbers.csv": ("Advanced Features", "Voice Mail"),
    "safforwarder.csv": ("Advanced Features", "SAF"),
    "emccfeatureconfig.csv": ("Advanced Features", "EMCC"),
    "lbmgroup.csv": ("Advanced Features", "Cluster View"),  # load balancer/backplane group config shown under cluster-wide view
    "intercompanymediaservice.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaservicese164transformation.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaservicesenrolledgroup.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaservicesenrolledpattern.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaservicesexclusiongroup.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaservicesexclusionnumber.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaservicesfeatureconfig.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaservicesfirewall.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaserviceslearnedroute.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaservicestrustelement.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaservicestrustgroup.csv": ("Advanced Features", "Intercompany Media Services"),
    "intercompanymediaengineserverconnections.csv": ("Advanced Features", "Intercompany Media Services"),
    "fallbackfeatureconfig.csv": ("Advanced Features", "Fallback"),
    "fallbackprofile.csv": ("Advanced Features", "Fallback"),
    "vpnfeatureconfig.csv": ("Advanced Features", "VPN"),
    "vpngateway.csv": ("Advanced Features", "VPN"),
    "vpngroup.csv": ("Advanced Features", "VPN"),
    "vpnprofile.csv": ("Advanced Features", "VPN"),
    "calledpartytracing.csv": ("Advanced Features", "Called Party Tracing"),
    "InfrastructureDevice.csv": ("Advanced Features", "ILS Configuration"),  # ILS/infra device inventory, closest available match
    "ccaprofile.csv": ("Advanced Features", "Call Control Agent Profile"),
    "dnalookupandsync.csv": ("Advanced Features", "Directory Number Alias Sync And Lookup"),
    "expresswayc.csv": ("Device", "Expressway-C"),

    # ---------------- Device ----------------
    "ctiroutepoint.csv": ("Device", "CTI Route Point"),
    "gatekeeper.csv": ("Device", "Gatekeeper"),
    "gateway.csv": ("Device", "Gateway"),
    "phone.csv": ("Device", "Phone"),
    "deviceprofile.csv": ("Device", "Phone"),  # device profiles (EM) are phone-like device objects
    "defaultdeviceprofile.csv": ("Device", "Phone"),
    "devicedefaults.csv": ("Device", "Phone"),
    "trunk.csv": ("Device", "Trunk"),
    "sipnormalizationscript.csv": ("Device", "Trunk"),  # SIP normalization scripts attach to trunks/profiles
    "att-header-passthrough.lua": ("Device", "Trunk"),
    "cisco-meeting-server-interop.lua": ("Device", "Trunk"),
    "cisco-telepresence-conductor-interop.lua": ("Device", "Trunk"),
    "cisco-telepresence-mcu-ts-direct-interop.lua": ("Device", "Trunk"),
    "diversion-counter.lua": ("Device", "Trunk"),
    "HCS-PCV-PAI-passthrough.lua": ("Device", "Trunk"),
    "redsky-alternate-id-interop.lua": ("Device", "Trunk"),
    "refer-passthrough.lua": ("Device", "Trunk"),
    "vcs-interop.lua": ("Device", "Trunk"),
    "rdp.csv": ("Device", "Remote Destination"),
    # Device Settings: templates/profiles that configure phone behavior
    "sipprofile.csv": ("Device", "Device Settings"),
    "phonebuttontemplate.csv": ("Device", "Device Settings"),
    "softkeytemplate.csv": ("Device", "Device Settings"),
    "commondeviceconfiguration.csv": ("Device", "Device Settings"),
    "commonphoneprofile.csv": ("Device", "Device Settings"),
    "universaldevicetemplate.csv": ("Device", "Device Settings"),
    "universallinetemplate.csv": ("Device", "Device Settings"),
    "audiocodecpreferencelists.csv": ("Device", "Device Settings"),
    "sdptransparencyprofile.csv": ("Device", "Device Settings"),
    "sdpvaluefromlist.csv": ("Device", "Device Settings"),
    "networkaccessprofile.csv": ("Device", "Device Settings"),
    "featurecontrolpolicy.csv": ("Device", "Device Settings"),
    "enterprisefeatureaccessconfiguration.csv": ("Device", "Device Settings"),
    "fgt.csv": ("Device", "Device Settings"),  # Feature Group Template, configures DN/line behavior defaults
    "wirelesslanprofile.csv": ("Device", "Headset and Accessories"),  # wireless/WiFi profiles for wireless handsets & headsets
    "wirelesslanprofilegroup.csv": ("Device", "Headset and Accessories"),
    "wifihotspotprofile.csv": ("Device", "Headset and Accessories"),

    # ---------------- Application ----------------
    "ipmaconfig.csv": ("Application", "Cisco Unified CM Assistant Configuration Wizard"),
    "phoneservices.csv": ("Application", "Plugins"),  # phone/IP service URLs, closest match to Application menu items

    # ---------------- User Management ----------------
    "appuser.csv": ("User Management", "Application User"),
    "appusercapfprofile.csv": ("User Management", "Application User"),
    "enduser.csv": ("User Management", "End User"),
    "endusercapfprofile.csv": ("User Management", "End User"),
    "userprofile.csv": ("User Management", "User Settings"),
    "role.csv": ("User Management", "User Settings"),
    "accesscntrlgrp.csv": ("User Management", "User Settings"),
    "accesslist.csv": ("User Management", "User Settings"),
    "siprealm.csv": ("User Management", "SIP Realm"),
    "selfprovisioning.csv": ("User Management", "Self-Provisioning"),
    "selfprovisioningselectedlanguage.csv": ("User Management", "Self-Provisioning"),
    "interclusterserviceprofile.csv": ("User Management", "Assign Presence Users"),  # intercluster presence/service profile assignment

    # ---------------- Bulk Administration ----------------
    "serviceprofile.csv": ("Bulk Administration", "Service Profile"),
    "timeperiod.csv": ("Bulk Administration", "Time Period / Time Schedule"),
    "timeschedule.csv": ("Bulk Administration", "Time Period / Time Schedule"),
}

# header.txt is metadata only, never rendered as a data table
SKIP_FILES = {"header.txt"}
