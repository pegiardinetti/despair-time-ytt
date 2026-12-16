#pylint:disable=W0105
# Source - https://stackoverflow.com/a/59207108

# Posted by AChampion

# Retrieved 2026-11-03, License - CC BY-SA 4.0



from __future__ import annotations

from enum import Enum, IntEnum
from collections import namedtuple
from typing import Self, Callable, Any, Args
from xml.etree import ElementTree as ET
import re, copy

"""
Process:
    for each line in the document:
        each command is converted to a read command and added to the list of actions
        plain text will be converted to a text-adding action
        a line-ending command will be.added at the end of a line
    for each command:
        run the read command, which will take the state and changed it according to its read arguments

The state is comprised of:
    the element tree
    a pen reference
    a current window pos
    a current window style
    other 
    
"""

class YTTWriterError(Exception):
    pass

############
# Settings #
############



#####################
# Utility functions #
#####################

def upper_hex(number : int, padding : int):
    """ Creates an uppercase hexadecimal string such as "#123456" """
    return str(hex(number))[2:].ljust(padding, '0').upper()

#################
# Value objects #
#################

class ObjectHashHolder:
    value : int

    def __init__(self, value : int = 0) -> None:
        self.value = value
    def add(self, value : int, size : int) -> None:
        self.value <<= size
        self.value += 0 if value is None else value

class Colour:
    """Contains colour values for pens"""
    value : int
    
    def __init__(self, rgb : int) -> None:
        """
        Initialises a colour value from an integer RGB code.

        Parameters:
            rgb (int): The hexadecimal RGB code as an integer between
                       0x000000 and 0xffffff inclusive.
        """
        if rgb < 0 or rgb > 0xffffff:
            raise ValueError("Colour value out of range: %s" % rgb)
        self.value = rgb

    def __repr__(self):
        return "#" + upper_hex(self.value, 6)
    
    @classmethod
    def from_rgb(cls, r : int, g : int, b : int) -> Self:
        """
        Creates a colour value from separate red, green and blue values.

        Parameters:
            r (int): The red value as an integer between 0x00
                and 0xff inclusive.
            
            g (int): The green value as an integer between 0x00
                and 0xff inclusive.
        
            b (int): The blue value as an integer between 0x00
                and 0xff inclusive.
        
        Returns
            Self: A colour with the specified red, green
                and blue values.
        """
        if r < 0 or r > 0xff:
            raise ValueError("Red value out of range: %s" % r)
        if g < 0 or g > 0xff:
            raise ValueError("Green value out of range: %s" % g)
        if b < 0 or b > 0xff:
            raise ValueError("Blue value out of range: %s" % b)
        return cls(r*0x10000 + g*0x100 + b)

class FontSize:
    value : int

    def __init__(self, value : int) -> None:
        self.value = value

    @classmethod
    def frac(cls, value : float) -> Self:
        """Converts fractional relative size to size value for YTT"""
        argval = int(value * 400 - 300)
        if argval < 0:
            raise ValueError(f"Text size cannot be less than 0.75; given {value:1.2}")
        return cls(argval)

    def get_frac(self) -> float:
        """Converts stored YTT size value to fractional relative size"""
        return self.value/400 + 0.75

class ScreenPos:
    """Contains position values for windows,
       and fuctions to set adjusted positions."""
    x : int
    y : int

    def __init__(self, x, y) -> None:
        self.x : int = x
        self.y : int = y

class Edge(IntEnum):
    """Edge typee values"""
    HARD = 1
    BEVEL = 2
    GLOW = 3
    SHADOW = 4

class Font(IntEnum):
    """Font face values"""
    SERIF = 1
    SERIF_MONO = 2
    SANS = 3
    SANS_MONO = 4
    FANTASY = 5
    CURSIVE = 6
    SMALLCAPS = 7

class VOffset(IntEnum):
    """Offset values regulating subscript and superscript"""
    SUBSCRIPT = 0
    SUPERSCRIPT = 2

class Ruby(IntEnum):
    """Ruby text values"""
    CONTENT = 1
    BRAKETS = 2
    ABOVE = 4
    BELOW = 5

class Anchor(IntEnum):
    """Anchor value for subtitle windows"""
    TOP_LEFT = 0
    TOP_CENTRE = 1
    TOP_RIGHT = 2
    CENTRE_LEFT = 3
    CENTRE = 4
    CENTRE_RIGHT = 5
    BOTTOM_LEFT = 6
    BOTTOM_CENTRE = 7
    BOTTOM_RIGHT = 8

class TextDirection(IntEnum):
    """Text direction values for subtitle windows"""
    RTL = 1
    VERTICAL = 2
    ROTATED_90ACW = 3

class Justify(IntEnum):
    """Text alignment values for subtitle windows"""
    LEFT = 0
    RIGHT = 1
    CENTRE = 2

Align = Justify

SRTTag = namedtuple("SRTTag", ["name", "attrs"], defaults=[None, None])

####################
# Pens and windows #
####################

class NamedValues:
    __slots__ = ()
    def __getattr__(self, name):
        if name in self.__slots__:
            return None
        else:
            raise AttributeError(f"Invalid attribute for {self.__class__.__name__}: {name}")
    def eq_attr(self, name, value):
        if name not in self.__slots__:
            raise ValueError(f"Invalid pen attribute: {name}")
        return (value == getattr(self, value))

    def __eq__(self, other):
        for name in self.__slots__:
            if not other.eq_attr(name, getattr(self, name)):
                return False
        return True
    
    def __getitem__(self, key : str):
        return getattr(self, key)
    
    def __setitem__(self, key : str, value : Any):
        setattr(self, key, value)
    
    def __delitem__(self, key : str):
        setattr(self, key, None)
    
    def copy(self) -> Self:
        cp = Pen()
        for attr in self.__slots__:
            setattr(cp, getattr(self, attr))
        return cp
    
    def merge(self, other : Self) -> Self:
        merged = self.copy()
        for attr in self.__slots__:
            if val := getattr(other, attr) is not None:
                setattr(merged, attr, val)
        return merged


class Pen(NamedValues):
    """ A YTT pen, containing styling information for text """
    __slots__ = ("base",
                 "bold",
                 "italics",
                 "under",
                 "colour",
                 "opacity",
                 "bg_colour",
                 "bg_opacity",
                 "edge",
                 "edge_colour",
                 "edge_opacity",
                 "font_face",
                 "font_size",
                 "ruby")

    def __init__(self, **properties):
        """
        Initialises a pen.
        Allowed parameters for properties are:
            base (string-like): the pen this is a variant of
            bold (bool): Whether or not the text is bold
            italics (bool): Whether or not the text is italic
            under (bool): Whether or not the text is underlined
            colour (Colour): Text colour
            opacity (int): Text opacity
            bg_colour (Colour): Background colour
            bg_opacity (int): Background opacity
            edge (Edge): Text edge type
            edge_colour (Colour): Text edge colour
            edge_opacity (int): Text edge opacity
            font_face (Font): Font used by the text
            font_size (FontSize): Size of text
            ruby (Ruby): Furigana mode
            """
        for name in properties.keys():
            setattr(self, name, properties[name])

class WinStyle(NamedValues):
    __slots__ = ("base_pen",
                 "pos",
                 "anchor",
                 "justify",
                 "text_dir")

    def __init__(self, **properties):
        """
        Initialises a window. base_pen parameter sets the default pen for the window.
        
        Allowed parameters for properties are:
            base_pen (PenRef): Position of the window on the screen
            pos (ScreenPos): Position of the window on the screen
            anchor (Anchor): Window anchoring point
            justify (Justify): Window text alignment
            text_dir (TextDirection): Window text direction
        """
        for name in properties.keys():
            setattr(self, name, properties[name])

#############################
# Command syntax definition #
#############################

class SyntaxConstDef:
    """ Definition of syntax constants (individual symbols) """
    value : str
    
    def __init__(self, symbol : str):
        self.value = re.escape(symbol)

    def re(self) -> str:
        return re.escape(self.value)

CMD_OP = SyntaxConstDef("\\") # Command starter
CMD_ARG_OP = SyntaxConstDef("{") # Command argument opener
CMD_ARG_SP = SyntaxConstDef(",") # Command argument separator
CMD_ARG_CL = SyntaxConstDef("}") # Command argument closer
CMD_CL = SyntaxConstDef(";") # Command closer

# Regular expression that defines a command.
# Captures the command name and the list of arguments.
CMD_RE = re.compile(CMD_OP.re() + r"(?P<cmd>\w+)" \
                   + r"(?P<args>" + CMD_ARG_OP.re() + r".*?" + CMD_ARG_CL.re() + r")?" \
                   + CMD_CL.re() + r"?")

# Regular expression that defines a list of arguments.
# Captures each command expression.
CMD_ARGS_RE = re.compile(CMD_ARG_OP.re() + r"(.*?)" \
                       + r"(?:" + CMD_ARG_SP.re() + r"(.*?))*" \
                       + CMD_ARG_CL.re())

##############################
# Command definition classes #
##############################

class CmdArgDef:
    """ Generic base class for command argument definitions """
    name : str
    evaluate : Callable[[str], Any] = lambda x : None

    def __init__(self, name : str, evaluate : Callable[[str], Any]) -> None:
        self.name = name
        self.evaluate = evaluate
    
class StrArgDef(CmdArgDef):
    """ Generic string argument definition """
    def __init__(self, name : str) -> Self:
        super().__init__(name, str)

class IntArgDef(CmdArgDef):
    """ Generic integer argument definition """    
    def __init__(self, name : str) -> Self:
        super().__init__(name, int)

class IntEnumArgDef(CmdArgDef):
    """ Generic integer enum argument definition """
    enum : type[IntEnum]
    aliases : dict[str, IntEnum]
    
    def eval_int_enum(self, value : str):
        if value in self.aliases.keys():
            return self.aliases[value]
        else:
            return self.enum(int(str))
    
    def __init__(self, name : str, enum : type[IntEnum], aliases : dict[str, Self]) -> Self:
        self.enum = enum
        self.aliases = aliases
        super().__init__(name, self.eval_int_enum)

class ColourArgDef(CmdArgDef):
    """ Generic colour argument definition """
    @staticmethod
    def eval_colour(value : str):
        return int(value.replace("#", ""), base=16)
    
    def __init__(self, name : str) -> Self:
        super().__init__(name, self.eval_colour)
ColorArgDef = ColourArgDef

class SizeArgDef(CmdArgDef):
    """ Generic font size argument definition """
    @staticmethod
    def eval_size(value: str):
        return FontSize.frac(float(value))
        
    def __init__(self, name : str) -> Self:
        super().__init__(name, self.eval_size)

class CmdDef:
    """ A command definition for syntax commands """
    name : str
    args : list[str]
    apply : Callable[[Self, DocState], None]
    
    def __init__(self, name : str, action : Callable[[DocState, Args], None], *args : CmdArgDef) -> None:
        self.name = name
        self.args = args
        self.apply = action
    
    def __repr__(self) -> str:
        txt = CMD_OP.value + self.name
        if self.args is not None and len(self.args) > 0:
            arg_names = [("<%s>" % arg.name) for arg in self.args]
            txt = txt + CMD_ARG_OP.value + CMD_ARG_OP.value.join(arg_names) \
                  + CMD_ARG_CL.value
        return txt
    
    def get_arg(self, name : str) -> Any:
        for arg in self.args:
            if arg.name == name:
                return arg.evaluate()

class ReadCmd:
    cmd_def: CmdDef
    arg_list : list
    def __init__(self, cmd_def : CmdDef, args : list[str|None]):
        if len(args) > len(cmd_def.args):
            raise ValueError(f"List of arguments for {cmd_def.name} is too long")
        self.cmd_def = cmd_def
        self.arg_list = [None]*len(args)
        for i, arg in enumerate(args):
            if arg is not None:
                self.arg_list[i] = cmd_def.args[i].evaluate(arg)
    def __call__(self, state : DocState):
        self.cmd_def.apply(state, *self.arg_list)
        
###################
# Command actions #
###################

class Partial:
    def __init__(self, func, **kwargs):
        self.func = func
        self.kwargs = kwargs
    def __call__(self, *args, **kwargs):
        return self.func(*args, **(self.kwargs | kwargs))

class Combine:
    def __init__(self, *actions : Callable):
        self.actions : list[Callable[[DocState, Args], None]] = actions
    
    def __call__(self, state : DocState, *args : Any):
        for action in self.actions:
            action(state, *args)

class SwitchPenAttr:
    def __init__(self, attr : str, srt : SRTTag | None = None):
        self.attr = attr
        self.srt = srt
    
    def head(self, state : DocState):
        curr_built_pen = state.curr_built_pen
        old_val = curr_built_pen.pen[self.attr]
        
        if old_val is None:
            old_val = state.pens.attr_base_value(curr_built_pen, self.attr)
        
        curr_built_pen.pen[self.attr] = not old_val
    
    def body(self, state : DocState):
        
        # Define the new "variant" for the base pen
        # of the current pen.
        curr_var = state.curr_pen.get_pen()
        
        # Sets the new variant to an empty pen
        # if the current pen is a base pen.
        if state.curr_pen.variant is None:
            curr_var = Pen()
        
        # If the attribute of interest is not None
        # on the current variant, it sets it
        # to be switched. This always fails on base pens,
        # for which the variant is empty
        if var_val := curr_var[self.attr] is not None:
            new_val = not var_val
        # If the attribute of interest is None,
        # it checks recursively the base of each base pen
        # until the attrubute is not None
        # or there are no more bases 
        else:
            new_val = not state.pens.attr_base_value(state.curr_pen.get_base(), self.attr)
        
        # Sets the variant attribute
        curr_var[self.attr] = new_val
        
        # Sets the current pen to the new variant,
        # or an old one if it matches.
        state.curr_pen = state.pens.get_variant_from_pen(curr_var)
        
        # Adds or removes the associated SRT tag
        if new_val:
            if self.srt is not None:
                state.curr_srt_list.append(self.srt)
        else:
            if self.srt is not None:
                for tag in state.curr_srt_list:
                    if tag.name == self.srt.name:
                        state.curr_srt_list.remove(tag)
                        break
                else:
                    raise YTTWriterError(f"Tried removing tag '{self.srt.name}' from SRT tags, but it could not be found")
        
    def __call__(self, state : DocState, *_):
        if state.curr_phase == ParserPhase.HEAD:
            self.head(state)
        elif state.curr_phase == ParserPhase.BODY:
            self.body(state)

class SetPenAttrs():
    def __init__(self, *attrs : str):
        self.attrs = attrs
    
    def head(self, state : DocState, *args : Args):
        curr_built_pen = state.curr_built_pen
        for i, arg in enumerate(args):
            curr_built_pen[self.attrs[i]] = arg
    
    def body(self, state : DocState, *args : Args):
        # Define the new "variant" for the base pen
        # of the current pen.
        curr_var = state.curr_pen.get_pen()
        
        # Sets the new variant to an empty pen
        # if the current pen is a base pen.
        if state.curr_pen.variant is None:
            curr_var = Pen()
        
        # Sets each attribute to the provided value
        for attr, arg in zip(self.attrs, args):
            curr_var[attr] = arg
        
        # Sets the current pen to the new variant,
        # or an old one if it matches.
        state.curr_pen = state.pens.get_variant_from_pen(curr_var)
    
    def __call__(self, state : DocState, *args : Args):
        if state.curr_phase == ParserPhase.HEAD:
            self.head(state, *args)
        elif state.curr_phase == ParserPhase.BODY:
            self.body(state, *args)


#######################
# Command definitions #
#######################

CMD_BOLD = CmdDef("b", SwitchPenAttr("b", SRTTag("b")))
CMD_ITALICS = CmdDef("i", SwitchPenAttr("i", SRTTag("i")))
CMD_UL = CmdDef("u", SwitchPenAttr("u", SRTTag("u")))
# CMD_STRIKE = CmdDef("s", SwitchPenAttr("s"))

CMD_ARG_COLOUR = ColourArgDef("colour")
CMD_ARG_OPACITY = IntArgDef("opacity")
CMD_ARG_EDGE_ALIASES = {"bevel": Edge.BEVEL,
                        "soft": Edge.GLOW,
                        "glow": Edge.GLOW,
                        "hard": Edge.HARD,
                        "solid": Edge.HARD}
CMD_ARG_EDGE = IntEnumArgDef("edge", Edge, CMD_ARG_EDGE_ALIASES)

CMD_FG = CmdDef("fg", SetPenAttrs("colour", "opacity"), CMD_ARG_COLOUR, CMD_ARG_OPACITY)
CMD_BG = CmdDef("bg", SetPenAttrs("bg_colour", "bg_opacity"),CMD_ARG_COLOUR, CMD_ARG_OPACITY)
CMD_EDGE = CmdDef("edge", SetPenAttrs("edge", "edge_colour", "edge_opacity"), CMD_ARG_EDGE, CMD_ARG_COLOUR, CMD_ARG_OPACITY)

CMD_ARG_FONT_ALIASES = {"serif" : Font.SERIF,
                        "serif-mono": Font.SERIF_MONO,
                        "serif-monospace": Font.SERIF_MONO,
                        "sans": Font.SANS,
                        "sans-serif": Font.SANS,
                        "sans-mono": Font.SANS_MONO,
                        "sans-serif-monospace": Font.SANS_MONO,
                        "fantasy": Font.FANTASY,
                        "casual": Font.FANTASY,
                        "cursive": Font.CURSIVE,
                        "small-caps": Font.SMALLCAPS}
CMD_ARG_FONT = IntEnumArgDef("font", Font, CMD_ARG_FONT_ALIASES)
CMD_FONT = CmdDef("ff", SetPenAttrs("font_face"), CMD_ARG_FONT)

CMD_ARG_SIZE = SizeArgDef("size")
CMD_SIZE = CmdDef("sz", SetPenAttrs("font_size"), CMD_ARG_SIZE)

# CMD_ARG_RUBY = IntEnumArgDef("ruby", Ruby)
# CMD_RUBY = CmdDef("ruby", CMD_ARG_RUBY)

CMD_ARG_PEN_ID = StrArgDef("pen-id")
CMD_NEWPEN = CmdDef("newpen", CMD_ARG_PEN_ID)
CMD_PEN = CmdDef("p", CMD_ARG_PEN_ID)
CMD_PEN_RESET = CmdDef("r")

##############
# THE PARSER #
##############

# Changes imported method so that it can accept all objects that can be converted to a string
_escape_attrib = ET._escape_attrib
ET._escape_attrib = lambda x : _escape_attrib(str(x))

class PenBase:
    name : str
    pen : Pen
    variants : list[Pen] = list()
    
    def __init__(self, pen : Pen, name : str):
        self.pen = pen
        self.name = name

class PenTracker:
    pens : list[PenBase] = []
    indices : dict[str, int] = dict()
    _temp : int | None = None
    
    def append(self, item : PenBase):
        self.pens.append(item)
        self.indices[item.name] = len(self.pens) - 1
    
    def get_id(self, name : str, var : int | None = None) -> str:
        idnum = 1
        pen_idx = self.indices[name]
        for i in range(pen_idx):
            idnum += len(self.pens[i]) + 1
        if var is None:
            return str(idnum)
        else:
            return str(idnum + var + 1)
    
    def base_from_name(self, name : str) -> PenBase:
        return self.pens[self.indices[name]]
    
    def attr_base_value(self, first_base : PenBase, attr : str) -> Any:
        curr_base = first_base.pen
        base_val = curr_base[attr]
        
        while curr_base.base is not None and base_val is None:
            curr_base = self.base_from_name(curr_base.base).pen
            base_val = curr_base[attr]
        
        return base_val
    
    def get_variant_from_pen(self, base : PenBase, variant_pen : Pen, temp : bool = True):
        """ Returns a reference to a pen variant """
        for attr in variant_pen.__dict__:
            if base.pen.eq_attr(attr, getattr(variant_pen, attr)):
                setattr(variant_pen, attr, None)
        if variant_pen.is_empty():
            return PenRef(self, base.name)
        for i, variant in enumerate(base.variants):
            if variant == variant_pen:
                return PenRef(self, base.name, i)
        if temp:
            if self._temp is not None:
                del self.pens[self._temp].variants[-1]
            self._temp = self.pens.index(base)
        base.variants.append(variant_pen)
        return PenRef(self, base.name, len(base.variants) - 1)
    
    def clear_temp(self, check_for_ref : PenRef):
        if self._temp is not None:
            if self.pens[self._temp].name != check_for_ref.name or len(self.pens[self._temp].variants) - 1 != check_for_ref.var:
                del self.pens[self._temp].variants[-1]
            self._temp = None

class PenRef:
    name : str
    tracker : PenTracker
    variant : int | None
    
    def __init__(self,
                 tracker : PenTracker,
                 name : str, 
                 variant : int | None = None):
        self.tracker = tracker
        self.name = name
        self.var = variant
        
    def __repr__(self):
        return self.tracker.get_id(self.name, self.var)
    
    def get_base(self) -> PenBase:
        return self.tracker.base_from_name(self.name)
    
    def get_pen(self) -> Pen:
        base = self.get_base()
        if self.var is None:
            return base.pen.copy()
        return base.variants[self.var].copy()
        
class ParserPhase(Enum):
    HEAD = 0
    BODY = 1
    INTERPOLATE = 99

class DocState:
    doc : ET.ElementTree
    pens : PenTracker
    windows : list
    curr_pen : PenRef
    curr_built_pen : PenBase
    # curr_win : Window
    curr_phase : ParserPhase
    curr_srt_list : list[SRTTag]
    defining : bool

class Parser:
    _curr : str
    _doc : DocState
    _cmds = dict[str, CmdDef]

    def __init__(self):
        pass

    def parse_lines(self, lines : list[str]) -> ET.ElementTree:
        _doc = ET.ElementTree()
        for line in lines:
            self._parse_line(line)
        self._clear_parser()
        return _doc

    def _parse_line(self, line: str):
        pass
        
    def _clear_parser(self):
        return ...
    
    





