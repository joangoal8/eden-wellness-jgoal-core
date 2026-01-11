from typing import List, Optional
from pydantic import BaseModel
from core.models.pokedex import Type, Ability, Move

# Base schemas (shared fields)
class TypeRead(BaseModel):
    id: int
    name: str

    class Config:
        from_attributes = True

class AbilityRead(BaseModel):
    id: int
    name: str
    short_effect: Optional[str] = None

    class Config:
        from_attributes = True

class MoveRead(BaseModel):
    id: int
    name: str
    type_id: int
    power: Optional[int] = None
    accuracy: Optional[int] = None
    pp: Optional[int] = None
    priority: int = 0
    damage_class: str
    flavor_text: Optional[str] = None
    type_data: Optional[TypeRead] = None

    class Config:
        from_attributes = True
    
class PokemonRead(BaseModel):
    id: int
    name: str
    hp: int
    attack: int
    defense: int
    special_attack: int
    special_defense: int
    speed: int
    sprite_official: Optional[str] = None
    sprite_icon: Optional[str] = None
    types: List[TypeRead] = []
    abilities: List[AbilityRead] = []
    
    class Config:
        from_attributes = True

class ItemRead(BaseModel):
    id: int
    name: str
    category: str
    cost: int
    effect: str
    short_effect: Optional[str] = None
    sprite_url: Optional[str] = None
    
    class Config:
        from_attributes = True
