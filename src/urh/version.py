VERSION = "0.0.6"
# Release name shown to users next to VERSION, which stays numeric for packaging (PEP 440, installers)
VERSION_NAME = "Kaiju Edition"
FULL_VERSION = "{} - {}".format(VERSION, VERSION_NAME)

if __name__ == "__main__":
    # To read out version easy on command line for InnoSetup
    print(VERSION)
